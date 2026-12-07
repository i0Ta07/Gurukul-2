from django.http import HttpResponse, HttpResponseBadRequest
from django.urls import reverse
from apps.orgs.mixins import TeacherRequiredMixin,OrgMembershipRequiredMixin,OrgOwnerAdminRequired,OrgOwnerRequired,AdminTeacherRequired
from django.views import View
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import render,get_object_or_404,redirect
from apps.orgs.models import OrgAdmin, OrgInvitation, OrgMembership, Organization
from apps.users.models import User
from django.core.exceptions import ValidationError
from apps.orgs.forms import OrgNameForm,CreateRootOrgForm,CreateOrgConfigForm,SendInvitationForm,CreateAdminForm,TransferOwnershipForm
from django.db import transaction
from config.utils import create_message_and_redirect
from apps.orgs.utils import ( OrgUserType,
    validata_create_child_org,validate_create_root_org,build_slug,
    resolve_parent_path_and_build_breadcrumbs,get_emails_from_excel,
    build_membership_slug,annotate_memberships,delete_root_org_otp_key,
    validate_rename_org,transfer_ownership_otp_key,
    )
from apps.classes.utils import ClassUserType
from django.core.cache import cache
from apps.orgs.utils import get_invitation_count_key
from django.contrib.auth.hashers import make_password,check_password
from config.utils import send_email, render_template_inside_modal, generate_numeric_otp
from config.settings import EMAIL_EXPIRY_DURATION
from django.template.loader import render_to_string
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync
from django.views import View
from django.db.models import Count
from apps.users.utils import send_notifications

class ViewRootOrgs(LoginRequiredMixin, TeacherRequiredMixin,View):
    template_name = "orgs/view_orgs_and_classrooms.html"

    def get(self, request, *args, **kwargs):
            created_orgs = Organization.get_root_nodes().filter(config__owner = request.user)
            memberships = annotate_memberships(
                OrgMembership.objects.filter(teacher= request.user).select_related("org")
            )
            orgs = [
                *build_slug(instance= created_orgs,role=OrgUserType.OWNER),
                *build_membership_slug(instance=memberships),
            ]
            context = {"orgs": orgs,"root_org_view":True}
            if request.htmx:
                    return render(request, "orgs/view_orgs_and_classrooms.html#view-org",context)
            return render(request, self.template_name, context)

# should only show the TLD orgs the user has created
class ViewChildOrgs(LoginRequiredMixin, TeacherRequiredMixin, OrgMembershipRequiredMixin, View):
    template_name = "orgs/view_orgs_and_classrooms.html"

    def get(self, request, *args, **kwargs):
        root_node,_ = self.get_root_current_org()
        org_path = kwargs.get("org_path")
        slugs = [slug for slug in org_path.strip("/").split("/") if slug]
        parent_node,breadcrumbs = resolve_parent_path_and_build_breadcrumbs(root_node =root_node,slugs=slugs)
        children = parent_node.get_children().order_by("name")
        template = root_node.config.template()
        current_depth = parent_node.get_depth()
        label = template[current_depth -1]
        owned_classrooms = parent_node.classrooms.filter(owner_id = request.user.id).order_by('name')
        remaining_classrooms = parent_node.classrooms.exclude(owner_id=request.user.id).order_by("name")
        classrooms = [
                *build_slug(owned_classrooms,org_path,ClassUserType.OWNER),
                *build_slug(remaining_classrooms,org_path)
            ]
        context = {
            "role":self.get_role(),
            "orgs":build_slug(children,org_path),
            "classrooms":classrooms,
            "parent_org_name": parent_node.name,
            "parent_org_id": parent_node.id,
            "parent_org_path":org_path,
            "breadcrumbs": breadcrumbs,
            "child_org_view": not owned_classrooms.exists() and not remaining_classrooms.exists() and current_depth != len(template),
            "classroom_view": not children.exists() and current_depth  == len(template),
            "label":label,
        }
        if request.htmx:
            return render(request, "orgs/view_orgs_and_classrooms.html#view-org",context)
            
        return render(request, self.template_name, context)

class CreateChildOrg(LoginRequiredMixin,TeacherRequiredMixin,OrgOwnerAdminRequired,View):
    template_name = "orgs/partials/create_child_org.html"
    form_class = OrgNameForm

    def get(self,request, *args, **kwargs):
        form = self.form_class()
        return render(request, self.template_name, {"form":form,**kwargs,})

    def post(self, request, *args, **kwargs):
        _,parent = self.get_root_current_org()

        # Load post data into the form
        form = self.form_class(request.POST)
        form_context = {"form":form,**kwargs,}
        if not form.is_valid():
            return render(request, self.template_name,form_context)
        org = form.save(commit=False) # need id of the created obj, henc form.save(commit = False), not Organization(**cleaned_data)
        org.created_by = request.user
        try:
            validata_create_child_org(parent = parent, instance=org)
        except ValidationError as e:
            form.add_error(field=None,error=e.message)
            return render(request, self.template_name,form_context)
        parent.add_child(instance=org)
        parent_org_path = kwargs['parent_org_path']
        row_context = {
            "org":build_slug(instance=org,parent_org_path=parent_org_path),"parent_org_path":parent_org_path,
            "child_org_view":True, 'role': self.get_role()
        }
        messages.success(request,message="Organization created successfully.")
        response = render(request, "orgs/view_orgs_and_classrooms.html#org-row",row_context)
        response['HX-Trigger'] = 'child-org-created'
        return response

class CreateRootOrgAndConfig(LoginRequiredMixin,TeacherRequiredMixin,View):
    template_name = "orgs/partials/create_root_and_config_org.html"
    root_form = CreateRootOrgForm
    config_form = CreateOrgConfigForm

    def get(self,request, *args, **kwargs):
        root_form = self.root_form()
        config_form = self.config_form()
        return render(request, self.template_name, {"root_form":root_form,"config_form":config_form})
    
    def post(self, request, *args, **kwargs):
        root_form = self.root_form(request.POST)
        config_form = self.config_form(request.POST)

        if not root_form.is_valid() or not config_form.is_valid():
            return render_template_inside_modal(request=request,template_name=self.template_name,context={
                "root_form": root_form,
                "config_form": config_form,                
            })
        
        org = root_form.save(commit=False) # Need commit= False to add created_by
        org.created_by = request.user

        try:
            validate_create_root_org(instance=org)
        except ValidationError as e:
            root_form.add_error(field=None,error=e.message)
            return render_template_inside_modal(request=request,template_name=self.template_name,context={
                "root_form": root_form,
                "config_form": config_form,                
            })
        
        org_config = config_form.save(commit=False)
        org_config.org = org
        org_config.owner = request.user

        with transaction.atomic(): # either both root and config are created or none
            Organization.add_root(instance = org)
            org_config.save()

        messages.success(request,"Root Organization created successfully")
        response = render(request,"orgs/view_orgs_and_classrooms.html#org-row", {
            "org": build_slug(instance= org, role= OrgUserType.OWNER),
            "root_org_view":True,
            }
        )
        response['HX-Trigger'] = 'root-org-created'
        return response

class SendInvitations(LoginRequiredMixin,TeacherRequiredMixin,OrgOwnerAdminRequired,View):
    template_name = "orgs/send_invitations.html"
    form_class = SendInvitationForm

    def get(self,request,*args, **kwargs):
        form = self.form_class()
        context = {'form':form, **kwargs}
        if request.htmx:
            return render(request,template_name="orgs/send_invitations.html#send-invitations",context=context)
        return render(request,template_name=self.template_name,context=context)       

    def post(self,request, *args, **kwargs):
        form = self.form_class(request.POST, request.FILES)
        if not form.is_valid():
            return render(request,template_name="orgs/send_invitations.html#send-invitations",context={'form':form, **kwargs})
        # If email is provided
        email = form.cleaned_data['email']
        
        if email:
            try:
                user = User.objects.get(email = email)
            except User.DoesNotExist:
                form.add_error("email","No such user exists. Kindly recheck the email.")
                return render(request,template_name="orgs/send_invitations.html#send-invitations",context={'form':form, **kwargs})
            root_org,_ = self.get_root_current_org()
            invitation = OrgInvitation(to_user=user,from_user=request.user,org=root_org,)
            try:
                invitation.full_clean()   
                invitation.save()
            except ValidationError as e:
                form.add_error(None,e)
                return render(request,template_name="orgs/send_invitations.html#send-invitations",context={'form':form, **kwargs})

            messages.success(request,"Request sent successfully")

            count = OrgInvitation.objects.filter(to_user_id=user.id).count()

            # Update invitation count in cache
            key = get_invitation_count_key(user_id = user.id)
            
            if (cur_count := cache.get(key,None)) is not None and cur_count != count :
                cache.set(key,count,900)
            channel_layer = get_channel_layer()
            invitation_icon = render_to_string(template_name="orgs/partials/invitation_icon.html",context={"invitation_count":count})
            async_to_sync(channel_layer.group_send)(
                f"user_notifications_{user.id}",
                {
                    "type":"sse",
                    "event_name": "invitation-count",
                    "html": invitation_icon.replace('\n','')
                }
            )
            url_path = reverse('view-invitations')
            async_to_sync(send_notifications)(users_id=[user.id],body=f'Invitation from {invitation.from_user.get_full_name()} to join {invitation.org.name}',code="info",url_path=url_path)

            # Render a fresh form
            return render(request,template_name="orgs/send_invitations.html#send-invitations",context={'form':self.form_class(), **kwargs})
        else:
            file =  form.cleaned_data['file']
            data = get_emails_from_excel(file)
            response = render(request,template_name="orgs/send_invitations.html#render-emails-from-file",context={"data":data, **kwargs})
            response['HX-Retarget'] = '#file_email_container'
            return response

class SendBulkInvitations(LoginRequiredMixin,TeacherRequiredMixin,OrgOwnerAdminRequired,View):
    def post(self,request, *args, **kwargs):
        root_org,_ = self.get_root_current_org()      
        email_ids = set(request.POST.getlist("emails"))
        users = (
            User.objects
            .filter(email__in=email_ids)
            .exclude(pk=request.user.pk) # 1. user is not inviting himself.
            .exclude(org_membership__org=root_org) # 2. requested user are not already part of the org.
            .exclude(received_invitation__org=root_org) # 3. If there is already an invitation
        )
        created_invitations = OrgInvitation.objects.bulk_create(
            [
                OrgInvitation(
                    to_user=user,
                    from_user=request.user,
                    org=root_org,
                )
                for user in users
            ]
        )
        url_path = reverse('view-invitations')
        async_to_sync(send_notifications)(users_id=[inv.to_user.id for inv in created_invitations],body=f'Invitation from {request.user.get_full_name()} to join {root_org.name}',code="info",url_path=url_path)

        counts = (
            OrgInvitation.objects
            .filter(to_user_id__in=[inv.to_user_id for inv in created_invitations])
            .values("to_user_id") # group by to_user_id
            .annotate(count=Count("id")) # count invitation rows in each group
        )
        channel_layer = get_channel_layer()
        for obj in counts:
            # Update invitation count in cache for only those who are online
            key = get_invitation_count_key(user_id = obj['to_user_id'])
            if (cur_count := cache.get(key,None)) is not None and cur_count != obj["count"] :
                cache.set(key,obj["count"],900)
            invitation_icon = render_to_string(template_name="orgs/partials/invitation_icon.html",context={"invitation_count":obj["count"]})
            async_to_sync(channel_layer.group_send)(
                f"user_notifications_{obj['to_user_id']}",
                {
                    "type":"sse",
                    "event_name": "invitation-count",
                    "html": invitation_icon.replace('\n','')
                }
            )

        messages.success(request,f"Sent {len(created_invitations)} invitations.")
        return render(request,template_name="orgs/send_invitations.html#send-invitations",context={'form':SendInvitationForm(),**kwargs})

class ViewInvitations(LoginRequiredMixin,TeacherRequiredMixin,View):
    template_name = "orgs/view_invitations.html"

    def get(self,request, *args, **kwargs):
        pending_invitations = OrgInvitation.objects.filter(to_user = request.user).order_by('-created_at')
        context = {"pending_invitations":pending_invitations}
        if request.htmx:
            return render(request,template_name="orgs/view_invitations.html#view-invitations",context=context)
        return render(request,template_name=self.template_name,context=context)

class CreateOrgMemberships(LoginRequiredMixin,TeacherRequiredMixin,View):
    def post(self,request, *args, **kwargs):
        inv_id = kwargs['invitation_id']
        inv_obj = get_object_or_404(OrgInvitation,pk=inv_id)
        action = request.POST.get("action")

        if action == "accept":
            membership = OrgMembership(org = inv_obj.org, teacher = inv_obj.to_user, created_by = inv_obj.from_user)
            try:
                membership.full_clean()
            except ValidationError as e:
                messages.error(request,e)
                return render(request,"partials/messages.html")
            membership.save()
            messages.success(request,f"You are now part of {membership.org.name}.")
        elif action == "reject":
            messages.warning(request,f"Request from {inv_obj.from_user.get_full_name()} to join {inv_obj.org.name} has been rejected.")
        else:
            return HttpResponseBadRequest("Invalid action")

        inv_obj.delete()

        user = request.user
        count = OrgInvitation.objects.filter(to_user_id=user.id).count()
        # Update invitation count in cache
        key = get_invitation_count_key(user_id = request.user.id)
        cache.set(key,count,900)
        channel_layer = get_channel_layer()
        invitation_icon = render_to_string(template_name="orgs/partials/invitation_icon.html",context={"invitation_count":count})
        async_to_sync(channel_layer.group_send)(
            f"user_notifications_{user.id}",
            {
                "type":"sse",
                "event_name": "invitation-count",
                "html": invitation_icon.replace('\n','')
            }
        )
        
        response = render(request,"partials/messages.html")
        response['HX-Trigger'] = "invitation-removed"
        return response
        
class CreateAdmins(LoginRequiredMixin,TeacherRequiredMixin,OrgOwnerRequired,View):
    template_name = "orgs/create_admin.html"
    form_class = CreateAdminForm

    def get(self,request, *args, **kwargs):
        root_org,_ = self.get_root_current_org()
        form = self.form_class(root_org= root_org)
        context = {'form':form,"root_org_name":root_org.name,**kwargs}
        if request.htmx:
            return render(request,template_name="orgs/create_admin.html#create-admin",context=context)
        return render(request,template_name=self.template_name,context=context)
    
    def post(self,request, *args, **kwargs):
        root_org,_ = self.get_root_current_org()
        form = self.form_class(request.POST,root_org= root_org)
        error_context = {'form':form,"root_org_name":root_org.name,**kwargs}

        if not form.is_valid():
            return render(request,template_name="orgs/create_admin.html#create-admin",context = error_context)
        membership_obj = form.cleaned_data['teachers']
        instance = OrgAdmin(membership = membership_obj,created_by = request.user)
        try:
            instance.full_clean()
        except ValidationError as e:
            form.add_error(None,e)
            return render(request,template_name="orgs/create_admin.html#create-admin",context = error_context)
        instance.save()
        messages.success(request,"Admin created successfully")
        # Render fresh form
        context = {'form':self.form_class(root_org = root_org),"root_org_name":root_org.name,**kwargs}
        return render(request,template_name="orgs/create_admin.html#create-admin",context = context)

class ViewRootOrgConfig(LoginRequiredMixin,TeacherRequiredMixin,OrgMembershipRequiredMixin,View):
    template_name = "orgs/view_root_config.html"

    def get(self,request, *args, **kwargs):
        root_org,_ = self.get_root_current_org()
        owner = root_org.config.owner
        memberships = OrgMembership.objects.filter(org=root_org).select_related('teacher')

        admins = [
            m.teacher
            for m in memberships.filter(admin__isnull=False)
        ]

        teachers = [
            m.teacher
            for m in memberships.filter(admin__isnull=True)
        ]
        role = self.get_role()
        is_admin_or_owner,is_owner,is_admin_or_teacher = False,False,False

        if role == OrgUserType.OWNER:
            is_owner = True
        if role in [OrgUserType.ADMIN, OrgUserType.OWNER]:
            is_admin_or_owner = True
        if role in [OrgUserType.ADMIN, OrgUserType.TEACHER]:
            is_admin_or_teacher = True

        context = {"owner":owner,"admins":admins,"teachers":teachers,"root_org_name":root_org.name,"root_org_id":root_org.id,"is_admin_or_owner":is_admin_or_owner,"is_owner":is_owner,"is_admin_or_teacher":is_admin_or_teacher,'role':role}
        if request.htmx:
            return render(request,template_name="orgs/view_root_config.html#view-root-config",context=context)
        return render(request,self.template_name,context)

class DeleteRootOrgSendOTP(LoginRequiredMixin,TeacherRequiredMixin,OrgOwnerRequired,View):
    def post(self,request, *args, **kwargs,):
        """User selected Yes on confirmation modal. Generate OTP, send it and save it in redis."""
        root_org,_ =self.get_root_current_org()
        key= delete_root_org_otp_key(user_id=request.user.id,org_id=root_org.id)
        if cache.get(key=key):
            messages.success(request,"An OTP has already been sent to your registered email.")
            return render(request, 'orgs/partials/delete_root_org_verify_otp.html', {"root_org_name":root_org.name,**kwargs})             
        otp = generate_numeric_otp(length=6)
        otp_hash = make_password(otp)
        cache.set(
            key=key,
            value={
                "otp_hash":otp_hash,
                "attempts":0
            },
            timeout=EMAIL_EXPIRY_DURATION
        )
        owner = root_org.config.owner
        send_email(
            email_template_name="orgs/delete_root_org_otp_email.txt",
            html_email_template_name="orgs/delete_root_org_otp_email.html",
            subject=f"Request for Deletion: {root_org.name}",
            receiver=[owner.email],
            context={"otp":otp,"root_org_name":root_org.name,"user_full_name":owner.get_full_name()}
        )
        return render(request, 'orgs/partials/delete_root_org_verify_otp.html', {"root_org_name":root_org.name,**kwargs})        

class DeleteRootOrg(LoginRequiredMixin,TeacherRequiredMixin,OrgOwnerRequired,View):
    def get(self,request,*args,**kwargs):
        """Show confirmation modal"""
        root_org,_ = self.get_root_current_org()
        return render(request, 'orgs/partials/delete_root_org.html', {"root_org_name":root_org.name,**kwargs})

    def post(self,request,*args,**kwargs):
        """Hanlde OTP submission"""
        root_org,_ = self.get_root_current_org()
        key = delete_root_org_otp_key(user_id=request.user.id, org_id=root_org.id)
        data = cache.get(key)
        if not data:
            return create_message_and_redirect(request,message="OTP expired",url='users-dashboard',code="error")
        data['attempts'] += 1

        if check_password(password=request.POST.get("otp"),encoded=data['otp_hash']):
            cache.delete(key)
            root_org.delete()
            response = HttpResponse("", status=200)
            response['HX-Trigger'] = "delete-root-otp-verified" # Close the modal
            return response
        elif data['attempts'] >= 3:
            cache.delete(key)
            return create_message_and_redirect(request,message="Maximum 3 attempts. Try again later.",url='users-dashboard',code="error")
        else:
            messages.error(request,message=f"Incorrect OTP. Attempts Remaining: {(3 - data['attempts'])}")
            cache.set(key=key,value=data,timeout=300)
            return  render_template_inside_modal(request=request,template_name='orgs/partials/delete_root_org_verify_otp.html',
                context={"root_org_name":root_org.name,**kwargs}
            )

class DeleteChildOrg(LoginRequiredMixin,TeacherRequiredMixin,OrgOwnerAdminRequired,View):
    def get(self,request,*args,**kwargs):
        _,org = self.get_root_current_org()
        return render(request, 'orgs/partials/delete_child_org.html', {"org_name":org.name,**kwargs})

    def post(self,request,*args,**kwargs):
        _,org = self.get_root_current_org()
        org.delete()
        return HttpResponse("", status=200)

class ViewOrgDetails(LoginRequiredMixin,TeacherRequiredMixin,OrgMembershipRequiredMixin,View):
    template_name = 'orgs/partials/view_org_details.html'
    def get(self,request,*args,**kwargs):
        _,org = self.get_root_current_org()
        return render(request,self.template_name,{'org':org})

class RevokeOrgMembership(LoginRequiredMixin,TeacherRequiredMixin,OrgOwnerAdminRequired,View):
    def get(self,request,*args, **kwargs):
        first_name, last_name = get_object_or_404(
            User.objects.values_list("first_name", "last_name"), # Return first_name and last_name inside a tuple, rather than whole user instance.
            pk=kwargs["teacher_id"], 
        )
        teacher_name = f"{first_name} {last_name}"
        return render(request,template_name="orgs/partials/revoke_org_membership.html",context={**kwargs,"teacher_name":teacher_name})

    def post(self,request,*args, **kwargs):
        root_org,_ = self.get_root_current_org()
        # In DB, a ForeignKey field like teacher is stored as a teacher_id column containing the primary key of the related User,
        #  so in OrgMembership table we have something like org_id, teacher_id
        mem_obj = get_object_or_404(OrgMembership,teacher_id = kwargs['teacher_id'],org_id = root_org.id)
        is_admin = OrgAdmin.objects.filter(membership_id = mem_obj.id).exists()
        if is_admin:
            messages.error(request,"Admin can only remove members.")
            return render(request=request,template_name="partials/modal_messages.html")
        mem_obj.delete()
        return HttpResponse("", status=200)

class RevokeOrgAdmin(LoginRequiredMixin,TeacherRequiredMixin,OrgOwnerRequired,View):
    def get(self, request, *args, **kwargs):
        first_name, last_name = get_object_or_404(
            User.objects.values_list('first_name','last_name'),
            pk=kwargs['admin_id']
        )
        admin_name = f"{first_name} {last_name}"
        return render(request,"orgs/partials/revoke_org_admin.html",{**kwargs,"admin_name":admin_name})

    def post(self,request,*args, **kwargs):
        root_org,_ = self.get_root_current_org()
        admin_obj = get_object_or_404(
            OrgAdmin,
            membership__teacher_id=kwargs["admin_id"],
            membership__org_id=root_org.id,
        )
        admin_obj.delete()
        return HttpResponse("", status=200)

class RenameOrg(LoginRequiredMixin,TeacherRequiredMixin,OrgOwnerAdminRequired,View):
    form_class = OrgNameForm
    template_name = "orgs/partials/rename_org.html"
    def get(self,request, *args, **kwargs):
        root_org,org = self.get_root_current_org()
        form  = self.form_class(instance=org)
        if root_org == org:
            context = {**kwargs,"form":form, "root_org_view":True,}
        else:
            context = {**kwargs,"form":form,"child_org_view":True}
        return render(request,self.template_name,context)

    def post(self, request, *args, **kwargs):
        root_org,org = self.get_root_current_org()
        form = self.form_class(request.POST,instance=org)
        is_root = (root_org == org)
        if not form.is_valid():
            return render_template_inside_modal(request=request,template_name=self.template_name,context={
                **kwargs,"form":form,"root_org_view":is_root, "child_org_view":not is_root
            })

        parent_org_path = kwargs.get('parent_org_path')
        if not parent_org_path and not is_root:
            return create_message_and_redirect(request,message="Invalid rename request",url="users-dashboard",code="error",)

        role = self.get_role()
        if is_root and role != OrgUserType.OWNER:
            return create_message_and_redirect(request,message="Only Owners can rename root organizations",url="users-dashboard",code="error",) 
        org = form.save(commit=False)
        try:
            if is_root:
                validate_rename_org(instance=org)
            else:
                validate_rename_org(instance=org, parent=org.get_parent())
        except ValidationError as e:
            form.add_error(field=None,error=e.message)
            return render_template_inside_modal(request=request,template_name=self.template_name,context={
                **kwargs,"form":form,"root_org_view":is_root, "child_org_view":not(is_root)
            })
            
        org.save(update_fields={"name"})
        if is_root:
            row_context = {
                "org":build_slug(instance=org,parent_org_path="",role=OrgUserType.OWNER),
                "root_org_view":True, 
            }
        else:
            row_context = {
                "org":build_slug(instance=org,parent_org_path=parent_org_path),"parent_org_path":parent_org_path,
                "child_org_view": True, 'role': role
            }            
        response = render(request, "orgs/view_orgs_and_classrooms.html#org-row",row_context)
        response['HX-Trigger'] = 'org-renamed'
        return response

class TransferRootOwnershipSendOTP(LoginRequiredMixin,TeacherRequiredMixin,OrgOwnerRequired,View):
    def post(self,request, *args, **kwargs):
        root_org,_ = self.get_root_current_org()
        form = TransferOwnershipForm(request.POST,root_org = root_org)
        if not form.is_valid():
            return render(request,
                'orgs/partials/transfer_root_ownership.html#transfer-root-ownership',
                {
                    "form": form,
                    "root_org_name": root_org.name,
                    **kwargs,
                }
            )

        new_owner_membership =  form.cleaned_data['admins']
        key = transfer_ownership_otp_key(owner_id=request.user.id,org_id=root_org.id)
        if cache.get(key=key):
            messages.success(request,"An OTP has already been sent to your registered email.")
            return render(request, 'orgs/partials/transfer_root_ownership_verify_otp.html', {"root_org_name":root_org.name,**kwargs})            
        otp = generate_numeric_otp(length=6)
        otp_hash = make_password(otp)
        cache.set(
            key=key,
            value={
                "otp_hash":otp_hash,
                "attempts":0,
                'new_owner_id':new_owner_membership.teacher.id
            },
            timeout=EMAIL_EXPIRY_DURATION
        )
        owner = root_org.config.owner
        send_email(
            email_template_name="orgs/transfer_root_ownership_otp_email.txt",
            html_email_template_name="orgs/transfer_root_ownership_otp_email.html",
            subject=f"Ownership Transfer: {root_org.name}",
            receiver=[owner.email],
            context={
                    "otp":otp,"root_org_name":root_org.name,"user_full_name":owner.get_full_name(),
                    "new_owner_username":new_owner_membership.teacher.username,"new_owner_name":new_owner_membership.teacher.get_full_name()
                }
        )
        messages.success(request,"OTP has been sent to registered email.")
        return render(request, 'orgs/partials/transfer_root_ownership_verify_otp.html', {"root_org_name":root_org.name,**kwargs})            
        # Save id in redis 
        # Send OTP and display OTP form

class TransferRootOwnership(LoginRequiredMixin,TeacherRequiredMixin,OrgOwnerRequired,View):
    form_class = TransferOwnershipForm
    def get(self, request, *args, **kwargs):
        root_org,_ = self.get_root_current_org()
        context = {"form":self.form_class(root_org = root_org),"root_org_name":root_org.name,**kwargs}
        if request.htmx:
            return render(request,"orgs/partials/transfer_ownership.html#transfer-root-ownership",context)
        return render(request,"orgs/partials/transfer_ownership.html",context)

    def post(self,request, *args, **kwargs):
        root_org,_ = self.get_root_current_org()
        key = transfer_ownership_otp_key(owner_id=request.user.id, org_id=root_org.id)
        data = cache.get(key)
        if not data:
            return create_message_and_redirect(request,message="OTP expired",url='users-dashboard',code="error")
        data['attempts'] += 1

        if check_password(password=request.POST.get("otp"),encoded=data['otp_hash']):
            new_owner_id = data['new_owner_id']
            with transaction.atomic():
                root_org.config.owner_id = new_owner_id
                root_org.config.save(update_fields=["owner_id"])
                prev_owner_membership = OrgMembership(teacher_id = request.user.id,org = root_org, created_by_id = new_owner_id)
                prev_owner_membership.save()
                # No need to delete admin since if membership is deleted the admin will also get deleted with .CASCADE
                new_owner_membership = get_object_or_404(OrgMembership, teacher_id = new_owner_id,org_id = root_org.id)
                new_owner_membership.delete()
                OrgAdmin.objects.create(
                    membership_id=prev_owner_membership.id,
                    created_by_id=new_owner_id,
                )
            cache.delete(key)
            response = redirect('view-root-orgs')
            response['HX-Trigger'] = "transfer-root-owner-otp-verified" # Close the modal
            return response
        elif data['attempts'] >= 3:
            cache.delete(key)
            return create_message_and_redirect(request,message="Maximum 3 attempts. Try again later.",url='users-dashboard',code="error")
        else:
            messages.error(request,message=f"Incorrect OTP. Attempts Remaining: {(3 - data['attempts'])}")
            cache.set(key=key,value=data,timeout=300)
            return  render_template_inside_modal(request=request,template_name='orgs/partials/transfer_root_ownership_verify_otp.html',
                context={"root_org_name":root_org.name,**kwargs}
            )
    # Check if user exists. 
    # Change the ownership if and only if he is the member of the org.
    # Demote the current user to admin.
    
class LeaveOrg(LoginRequiredMixin,TeacherRequiredMixin,AdminTeacherRequired,View):
    def get(self,request,*args,**kwargs):
        root_org,_ = self.get_root_current_org()
        return render(request,"orgs/partials/leave_org.html",{"root_org_name":root_org.name,**kwargs})

    def post(self,request,*args,**kwargs):
        root_org,_ = self.get_root_current_org()
        membership = get_object_or_404(OrgMembership, org_id = root_org.id, teacher_id = request.user.id)
        membership.delete()
        return create_message_and_redirect(request,message=f"You are no longer the part of {root_org.name}.",url='view-root-orgs',code="info")

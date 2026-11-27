from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import render
from django.views import View
from apps.orgs.mixins import OrgMembershipRequiredMixin, TeacherRequiredMixin
from apps.orgs.utils import OrgUserType
from apps.quizzes.forms import QuizForm, SearchQuizForm, SectionForm
from apps.quizzes.mixins import QuizOrgMembershipRequired, QuizOwnerOrgAdminOwnerRequiredMixin, SectionQuizOwnerOrgAdminOwnerRequiredMixin
from apps.quizzes.models import Question, Quiz, Section
from apps.resources.forms import OrgFilterForm
from config.utils import create_message_and_redirect, render_template_inside_modal
from django.template.loader import render_to_string
# Create your views here.

class SearchQuizzesView(LoginRequiredMixin,TeacherRequiredMixin, OrgMembershipRequiredMixin,View):
    template_name = "quizzes/search_quizzes.html"
    template_partial_name = "quizzes/search_quizzes.html#search-quizzes"
    search_quiz_form_class=SearchQuizForm
    org_fitler_form_class = OrgFilterForm

    def get(self,request,*args,**kwargs):
        root,_ = self.get_root_current_org()
        search_quiz_form = self.search_quiz_form_class()
        org_fitler_form = self.org_fitler_form_class(root_org = root.id)
        context = {'search_quiz_form':search_quiz_form,'org_fitler_form':org_fitler_form,'org_id':root.id,'org_name':root.name}
        if request.htmx:
            return render(request,self.template_partial_name,context)
        return render(request,self.template_name,context)

    def post(self,request,*args,**kwargs):
            root,_ = self.get_root_current_org()
            search_quiz_form = self.search_quiz_form_class(request.POST)
            org_fitler_form = self.org_fitler_form_class(request.POST,root_org = root.id)
            if not search_quiz_form.is_valid() or not org_fitler_form.is_valid():
                return render(request,self.template_partial_name,context = {
                    'search_quiz_form':search_quiz_form,'org_fitler_form':org_fitler_form,'org_id':root.id,'org_name':root.name
                    }
                )
            
            org_filter_fields = {
                field: org_fitler_form.cleaned_data[field]
                for field in org_fitler_form.changed_data
            }

            if not org_filter_fields and not search_quiz_form.cleaned_data['title']:
                messages.error(request,"Need something to continue search. Name, type or fitler")
                return render(request,"partials/messages.html")

            quizzes = Quiz.objects.filter(root_id = root.id)

            if org_filter_fields:
                quizzes = quizzes.filter(snapshots__contains=[org_filter_fields])

            if search_quiz_form.cleaned_data['title']:
                quizzes = quizzes.filter(title__icontains=search_quiz_form.cleaned_data['title'])

            return render(request,'quizzes/search_quizzes.html#render-results',context={'quizzes':quizzes,'org_id':root.id})

class CreateQuizView(LoginRequiredMixin,TeacherRequiredMixin,OrgMembershipRequiredMixin, View):
    form_class = QuizForm
    template_name = "quizzes/create_quiz.html"
    template_partial_name = 'quizzes/create_quiz.html#create-quiz'

    def get(self,request,*args,**kwargs):
        root,_ = self.get_root_current_org()
        form = self.form_class()
        context = {'org_id':root.id,'form':form,"org_name":root.name}
        if request.htmx:
            return render(request,self.template_partial_name,context)
        return render(request,self.template_name,context)

    def post(self,request,*args,**kwargs):
        root,_ = self.get_root_current_org()
        form = self.form_class(request.POST)
        if not form.is_valid():
            return render(request,self.template_partial_name,{'org_id':root.id,'form':form,"org_name":root.name})

        quiz = form.save(commit=False)
        quiz.created_by_id = request.user.id
        quiz.root_id = root.id
        quiz.save()
        return create_message_and_redirect(request,"Quiz created successfully",url='view-quiz',url_kwargs={'org_id':root.id,'quiz_id':quiz.id},code="success")


class ViewQuiz(LoginRequiredMixin,TeacherRequiredMixin,OrgMembershipRequiredMixin,QuizOrgMembershipRequired,View):
    template_name = 'quizzes/view_quiz.html'
    template_partial_name = 'quizzes/view_quiz.html#view-quiz'

    def get(self,request,*args,**kwargs):
        quiz = self.get_quiz()
        role = self.get_role()
        can_edit_quiz = False
        if role in [OrgUserType.ADMIN,OrgUserType.OWNER] or quiz.created_by_id == request.user.id:
            can_edit_quiz = True
        root,_ = self.get_root_current_org()
        sections = Section.objects.filter(quiz_id=quiz.id).select_related('created_by').only('created_by__first_name','created_by__last_name','title','index').order_by('index')
        context = {'sections':sections,'quiz':quiz,'quiz_id':quiz.id,'org_id':root.id,'root_name':root.name,'can_edit_quiz':can_edit_quiz,'role':role}
        if request.htmx:
            return render(request,self.template_partial_name,context)
        return render(request,self.template_name,context)

class EditQuiz(LoginRequiredMixin,TeacherRequiredMixin,QuizOwnerOrgAdminOwnerRequiredMixin,View):
    form_class = QuizForm
    template_name = 'quizzes/partials/edit_quiz.html'

    def get(self,request,*args,**kwargs):
        quiz = self.get_quiz()
        root,_ = self.get_root_current_org()
        form = self.form_class(instance=quiz)
        context = {'form':form,'org_id':root.id,'quiz_id':quiz.id}
        return render(request,self.template_name,context)

    def post(self,request,*args,**kwargs):
        quiz = self.get_quiz()
        root,_ = self.get_root_current_org()
        form = self.form_class(request.POST,instance=quiz)
        if not form.is_valid():
            return render(request,self.template_name,{'form':form,'org_id':root.id,'quiz_id':quiz.id})
        form.save()
        messages.success(request,message="Quiz Updated successfully",)
        return render(request,self.template_name,{'form':self.form_class(instance=quiz),'org_id':root.id,'quiz_id':quiz.id})

class AddSection(LoginRequiredMixin,TeacherRequiredMixin,SectionQuizOwnerOrgAdminOwnerRequiredMixin,View):
    form_class = SectionForm
    template_name = 'quizzes/partials/add_section.html'

    def get(self,request,*args,**kwargs):
        role,quiz = self.get_role(),self.get_quiz()
        root,_ = self.get_root_current_org()
        if role not in [OrgUserType.ADMIN,OrgUserType.OWNER] and quiz.created_by_id != request.user.id:
            return HttpResponse("<p class='text-center'>You do not have permission to add sections to this quiz</p>",status=200)
        form = self.form_class()
        return render(request,self.template_name,{'form':form,'org_id':root.id,'quiz_id':quiz.id})

    def post(self,request,*args,**kwargs):
        role,quiz = self.get_role(),self.get_quiz()
        root,_ = self.get_root_current_org()
        if role not in [OrgUserType.ADMIN,OrgUserType.OWNER] and quiz.created_by_id != request.user.id:
            return HttpResponse("<p class='text-center'>You do not have permission to add sections to this quiz</p>",status=200)
        form = self.form_class(request.POST)
        if not form.is_valid():
            return render_template_inside_modal(request,self.template_name,{'form':form,'org_id':root.id,'quiz_id':quiz.id})
        section = form.save(commit=False)
        number_of_sections = Section.objects.filter(quiz_id = quiz.id).count()
        section.index = number_of_sections + 1
        section.quiz_id= quiz.id
        section.created_by_id= request.user.id
        section.save()
        messages.success(request,"Section added successfully")
        response = render(request,"quizzes/view_quiz.html#section-row",{'section':section,'org_id':root.id,'quiz_id':quiz.id})
        response['HX-Trigger'] = 'section-added'
        return response

class RenameSection(LoginRequiredMixin,TeacherRequiredMixin,SectionQuizOwnerOrgAdminOwnerRequiredMixin,View):
    form_class =  SectionForm
    template_name = "quizzes/partials/rename_section.html"
    def get(self,request,*args,**kwargs):
        role,quiz = self.get_role(),self.get_quiz()
        section = self.get_section()
        root,_ = self.get_root_current_org()
        if role not in [OrgUserType.ADMIN,OrgUserType.OWNER] and quiz.created_by_id != request.user.id:
            return HttpResponse("<p class='text-center'>You do not have permission edit the quiz to this quiz</p>",status=200)
        form = self.form_class(instance=section)
        return render(request,self.template_name,{'form':form,'section_id':section.id,'quiz_id':quiz.id,'org_id':root.id})
        
    def post(self,request,*args,**kwargs):
        role,quiz = self.get_role(),self.get_quiz()
        section = self.get_section()
        root,_ = self.get_root_current_org()
        if role not in [OrgUserType.ADMIN,OrgUserType.OWNER] and quiz.created_by_id != request.user.id:
            return HttpResponse("<p class='text-center'>You do not have permission edit the quiz to this quiz</p>",status=200)
        form = self.form_class(request.POST,instance=section)
        if not form.is_valid():
            return render_template_inside_modal(request,self.template_name,{'form':form,'section_id':section.id,'quiz_id':quiz.id,'org_id':root.id})
        form.save()
        messages.success(request,"Section renamed successfully")
        response = render(request,"quizzes/view_quiz.html#section-row",{'section':section,'org_id':root.id,'quiz_id':quiz.id})
        response['HX-Trigger'] = 'section-renamed'
        return response

class DeleteSection(LoginRequiredMixin,TeacherRequiredMixin,SectionQuizOwnerOrgAdminOwnerRequiredMixin,View):
    template_name = "quizzes/partials/delete_section.html"
    def get(self,request,*args,**kwargs):
        role,quiz = self.get_role(),self.get_quiz()
        section = self.get_section()
        root,_ = self.get_root_current_org()
        if role not in [OrgUserType.ADMIN,OrgUserType.OWNER] and quiz.created_by_id != request.user.id:
            return HttpResponse("<p class='text-center'>You do not have permission edit the quiz to this quiz</p>",status=200)
        question_exist = Question.objects.filter(section_id=section.id).exists()
        if question_exist:
            return HttpResponse("<p class='text-center'>There are questions attached to this section. Flush the section first and continue.</p>")
        return render(request,self.template_name,{'section':section,'org_id':root.id,'quiz_id':quiz.id,'quiz_title':quiz.title})

    def post(self,request,*args,**kwargs):
        role,quiz = self.get_role(),self.get_quiz()
        current_section = self.get_section()
        root,_ = self.get_root_current_org()
        if role not in [OrgUserType.ADMIN,OrgUserType.OWNER] and quiz.created_by_id != request.user.id:
            return HttpResponse("<p class='text-center'>You do not have permission edit the quiz to this quiz</p>",status=200)
        question_exist = Question.objects.filter(section_id=current_section.id).exists()
        if question_exist:
            return HttpResponse("<p class='text-center'>There are questions attached to this section. Flush the section first and continue.</p>")
        greater_index_sections = Section.objects.filter(quiz_id=quiz.id,index__gt=current_section.index)
        html = ""
        with transaction.atomic():
            current_section.delete()

            for section in greater_index_sections:
                section.index -= 1
                html += render_to_string(template_name='quizzes/partials/section_oob.html',context={'section':section,'org_id':root.id,'quiz_id':quiz.id})

            Section.objects.bulk_update(greater_index_sections, ['index'])

        response = HttpResponse(html)
        response['HX-Trigger'] = 'section-deleted'
        return response

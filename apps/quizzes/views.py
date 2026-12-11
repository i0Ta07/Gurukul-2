from decimal import Decimal
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import IntegrityError, transaction
from django.db.models import Q, Exists, OuterRef,Count, F
from django.http import HttpResponse
from django.shortcuts import render,get_object_or_404
from django.urls import reverse
from django.views import View
from apps.classes.mixins import ClassroomMembershipRequired, ClassroomOwnerTeacherOrgAdminOwnerRequired
from apps.classes.models import Classroom
from apps.classes.utils import generate_classroom_hierarchy
from apps.orgs.mixins import OrgMembershipRequiredMixin, StudentRequiredMixin, TeacherRequiredMixin
from apps.orgs.utils import OrgUserType
from apps.quizzes.forms import OptionForm, QuestionForm, EditSectionForm, MoveSectionForm, QuizForm, QuizTitleForm, SectionTitleForm
from apps.quizzes.mixins import OptionQuestionMixin, QuestionSectionMixin, QuizClassroomRequiredMixin, QuizOrgMembershipRequired, QuizOwnerOrgAdminOwnerRequiredMixin, SectionQuizMixin
from apps.quizzes.models import Attempt, Option, Question, Quiz, QuizClassMembership, Section
from apps.quizzes.utils import get_quiz_total_marks
from apps.resources.forms import OrgFilterForm
from apps.users.utils import create_send_notification_and_update_icon, get_classroom_users_ids
from config.utils import create_message_and_redirect, render_template_inside_modal
from django.template.loader import render_to_string
from django.core.paginator import Paginator
from asgiref.sync import async_to_sync

QUIZ_VERSION_INCREMENT = Decimal(0.01)

class SearchQuizzes(LoginRequiredMixin,TeacherRequiredMixin, OrgMembershipRequiredMixin,View):
    template_name = "quizzes/search_quizzes.html"
    template_partial_name = "quizzes/search_quizzes.html#search-quizzes"
    search_quiz_form_class=QuizTitleForm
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

class CreateQuiz(LoginRequiredMixin,TeacherRequiredMixin,OrgMembershipRequiredMixin, View):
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
        return create_message_and_redirect(request,"Quiz created successfully",url='view-quiz-teacher',url_kwargs={'org_id':root.id,'quiz_id':quiz.id},code="success")

class ViewQuizTeacher(LoginRequiredMixin,TeacherRequiredMixin,OrgMembershipRequiredMixin,QuizOrgMembershipRequired,View):
    template_name = 'quizzes/view_quiz_teacher.html'
    template_partial_name = 'quizzes/view_quiz_teacher.html#view-quiz-teacher'

    def get(self,request,*args,**kwargs):
        quiz = self.get_quiz()
        role = self.get_role()
        can_edit_quiz = False
        if role in [OrgUserType.ADMIN,OrgUserType.OWNER] or quiz.created_by_id == request.user.id:
            can_edit_quiz = True
        root,_ = self.get_root_current_org()
        sections = Section.objects.filter(quiz_id=quiz.id).select_related('created_by').only('created_by__first_name','created_by__last_name','title','index').order_by('index')
        quiz_total_marks = get_quiz_total_marks(quiz_id=quiz.id)
        context = {'sections':sections,'quiz':quiz,'quiz_id':quiz.id,'org_id':root.id,'root_name':root.name,'can_edit_quiz':can_edit_quiz,'role':role,'quiz_total_marks':quiz_total_marks}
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
        if not form.is_valid(): # after .is_valid the quiz instance will be updated with new value in memory.
            return render(request,self.template_name,{'form':form,'org_id':root.id,'quiz_id':quiz.id})
        
        config_fields = ['marks_per_question','time_limit','negative_marks_per_question']
        changed_config_fields = {f :None for f in config_fields if f in form.changed_data}
        with transaction.atomic():
            if changed_config_fields:
                Section.objects.filter(quiz_id=quiz.id).update(
                    **changed_config_fields
                )
            if 'marks_per_question' in changed_config_fields:
                old_marks = form.initial.get('marks_per_question')
                if old_marks and old_marks > 0:
                    Section.objects.filter(quiz_id=quiz.id).update(
                        total_marks=(F('total_marks') * form.cleaned_data['marks_per_question']) / old_marks,
                    )
        if form.changed_data != ['title']:
            quiz.version += QUIZ_VERSION_INCREMENT
            form.changed_data.append('version')
        form.save()  
        messages.success(request,message="Quiz Updated successfully",)
        return render(request,self.template_name,{'form':self.form_class(instance=quiz),'org_id':root.id,'quiz_id':quiz.id})

class DeleteQuiz(LoginRequiredMixin,TeacherRequiredMixin,QuizOwnerOrgAdminOwnerRequiredMixin,View):
    template_name = "quizzes/partials/delete_quiz.html"

    def get(self,request,*args,**kwargs):
        quiz = self.get_quiz()
        root,_ = self.get_root_current_org()
        if QuizClassMembership.objects.filter(quiz_id = quiz.id).exists():
            return HttpResponse("<p class='text-center font-bold'>The Quiz is attached to classroom, hence it cannot be deleted.</p>")
        return render(request,self.template_name,context={'org_id':root.id,'quiz_id':quiz.id,})

    def post(self,request,*args,**kwargs):
        quiz = self.get_quiz()
        root,_ = self.get_root_current_org()
        if QuizClassMembership.objects.filter(quiz_id = quiz.id).exists():
            return HttpResponse("<p class='text-center font-bold'>The Quiz is attached to classroom, hence it cannot be deleted.</p>")
        quiz.delete()
        response = HttpResponse()
        response['HX-Trigger'] = 'quiz-deleted'
        return response

class AddSection(LoginRequiredMixin,TeacherRequiredMixin,QuizOwnerOrgAdminOwnerRequiredMixin,View):
    form_class = SectionTitleForm
    template_name = 'quizzes/partials/add_section.html'

    def get(self,request,*args,**kwargs):
        quiz = self.get_quiz()
        root,_ = self.get_root_current_org()
        form = self.form_class()
        return render(request,self.template_name,{'form':form,'org_id':root.id,'quiz_id':quiz.id})

    def post(self,request,*args,**kwargs):
        quiz = self.get_quiz()
        root,_ = self.get_root_current_org()
        form = self.form_class(request.POST)
        if not form.is_valid():
            return render_template_inside_modal(request,self.template_name,{'form':form,'org_id':root.id,'quiz_id':quiz.id})
        section = form.save(commit=False)
        number_of_sections = Section.objects.filter(quiz_id = quiz.id).count()
        section.index = number_of_sections + 1
        section.quiz_id= quiz.id
        section.created_by_id= request.user.id
        section.save()
        quiz.version += QUIZ_VERSION_INCREMENT
        quiz.save(update_fields=['version'])
        messages.success(request,"Section added successfully")
        response = render(request,"quizzes/view_quiz_teacher.html#section-row",{'section':section,'org_id':root.id,'quiz_id':quiz.id,'can_edit_quiz':True})
        response['HX-Trigger'] = 'section-added'
        return response

class RenameSection(LoginRequiredMixin,TeacherRequiredMixin,QuizOwnerOrgAdminOwnerRequiredMixin,SectionQuizMixin,View):
    form_class =  SectionTitleForm
    template_name = "quizzes/partials/rename_section.html"
    def get(self,request,*args,**kwargs):
        quiz = self.get_quiz()
        section = self.get_section()
        root,_ = self.get_root_current_org()
        form = self.form_class(instance=section)
        return render(request,self.template_name,{'form':form,'section_id':section.id,'quiz_id':quiz.id,'org_id':root.id})
        
    def post(self,request,*args,**kwargs):
        quiz = self.get_quiz()
        section = self.get_section()
        root,_ = self.get_root_current_org()
        form = self.form_class(request.POST,instance=section)
        if not form.is_valid():
            return render_template_inside_modal(request,self.template_name,{'form':form,'section_id':section.id,'quiz_id':quiz.id,'org_id':root.id})
        form.save()
        messages.success(request,"Section renamed successfully")
        response = render(request,"quizzes/view_quiz_teacher.html#section-row",{'section':section,'org_id':root.id,'quiz_id':quiz.id,'can_edit_quiz':True})
        response['HX-Trigger'] = 'section-renamed'
        return response

class DeleteSection(LoginRequiredMixin,TeacherRequiredMixin,QuizOwnerOrgAdminOwnerRequiredMixin,SectionQuizMixin,View):
    template_name = "quizzes/partials/delete_section.html"
    def get(self,request,*args,**kwargs):
        quiz = self.get_quiz()
        section = self.get_section()
        root,_ = self.get_root_current_org()
        question_exist = Question.objects.filter(section_id=section.id).exists()
        if question_exist:
            return HttpResponse("<p class='text-center'>There are questions attached to this section. Flush the section first and continue.</p>")
        return render(request,self.template_name,{'section':section,'org_id':root.id,'quiz_id':quiz.id,'quiz_title':quiz.title})

    def post(self,request,*args,**kwargs):
        quiz = self.get_quiz()
        current_section = self.get_section()
        root,_ = self.get_root_current_org()

        greater_index_sections = Section.objects.filter(quiz_id=quiz.id,index__gt=current_section.index).order_by('index')
        with transaction.atomic():
            if Question.objects.filter(section_id=current_section.id).exists():
                return HttpResponse("<p class='text-center'>There are questions attached to this section. Flush the section first and continue.</p>")
            current_section.delete()
            for section in greater_index_sections:
                section.index -= 1

            Section.objects.bulk_update(greater_index_sections, ['index'])
            quiz.version += QUIZ_VERSION_INCREMENT
            quiz.save(update_fields=['version'])

        html = ""
        for section in greater_index_sections:
            html += render_to_string(template_name='quizzes/partials/section_oob.html',context={'section':section,'org_id':root.id,'quiz_id':quiz.id,'can_edit_quiz':True})

        response = HttpResponse(html)
        response['HX-Trigger'] = 'section-deleted'
        return response

class MoveSection(LoginRequiredMixin,TeacherRequiredMixin,QuizOwnerOrgAdminOwnerRequiredMixin,SectionQuizMixin,View):
    form_class = MoveSectionForm
    template_name = "quizzes/partials/move_section.html"

    def get(self,request,*args,**kwargs):
        root,_ = self.get_root_current_org()
        quiz,section = self.get_quiz(),self.get_section()
        form = self.form_class()
        return render(request,self.template_name,{'form':form,'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id,'section_title':section.title})

    def post(self,request,*args,**kwargs):
        root,_ = self.get_root_current_org()
        quiz,section = self.get_quiz(),self.get_section()
        form = self.form_class(request.POST)
        if not form.is_valid():
            return render(request,self.template_name,{'form':form,'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id,'section_title':section.title})
        direction  = form.cleaned_data['direction']

        if direction == 'L':
            other_section = Section.objects.filter(quiz_id= quiz.id,index = section.index -1 if section.index > 1 else 1).first()
            if other_section and other_section == section:
                return  HttpResponse("<p class='text-center font-bold'> You cannot swap the first section. </p>")
            with transaction.atomic():
                other_section.index +=1
                section.index -= 1
                Section.objects.bulk_update([other_section,section],['index'])
        else:
            other_section = Section.objects.filter(quiz_id= quiz.id,index = section.index +1).first()
            if not other_section:
                return  HttpResponse("<p class='text-center font-bold'> Target section does not exist. </p>")
            with transaction.atomic():
                other_section.index -=1
                section.index += 1
                Section.objects.bulk_update([other_section,section],['index'])
        quiz.version += QUIZ_VERSION_INCREMENT
        quiz.save(update_fields=['version'])
        html = render_to_string('quizzes/view_quiz_teacher.html#section-row',{'section':other_section,'org_id':root.id,'quiz_id':quiz.id,'can_edit_quiz':True})
        html += render_to_string('quizzes/partials/render_moved_section.html',{'section':section,'org_id':root.id,'quiz_id':quiz.id,'can_edit_quiz':True,'swap_method_and_target_id':f'outerHTML:#section-{other_section.id}'})
        response = HttpResponse(html)
        response['HX-Retarget'] = f'#section-{section.id}'
        response['HX-Reswap'] = 'outerHTML'
        response['HX-Trigger'] = 'section-moved'
        return response            

class ViewSection(LoginRequiredMixin,TeacherRequiredMixin,OrgMembershipRequiredMixin,SectionQuizMixin,View):
    tempalte_name = 'quizzes/view_section.html'
    template_partial_name= 'quizzes/view_section.html#view-section'
    def get(self,request,*args,**kwargs):
        section,quiz =  self.get_section(),self.get_quiz()
        role = self.get_role()
        can_edit_quiz = False
        if role in [OrgUserType.ADMIN,OrgUserType.OWNER] or quiz.created_by_id == request.user.id:
            can_edit_quiz = True
        root,_ = self.get_root_current_org()
        questions = (Question.objects.filter(section_id=section.id)
            .select_related('created_by')
            .prefetch_related('options')
            .order_by('-created_at'))
        page = kwargs.get('page')
        p = Paginator(questions,5)
        page_questions = p.get_page(page)
        page_range = p.page_range
        last_page = len(page_range)
        context = {
            'current_page':page,'questions':page_questions,'org_id':root.id,'section':section,'section_id':section.id,
            'quiz_id':quiz.id,'page_range':page_range,'can_edit_quiz':can_edit_quiz,'quiz_negative_marks_per_question':quiz.negative_marks_per_question,'quiz_marks_per_question':quiz.marks_per_question,'quiz_time_limit':quiz.time_limit}
        if len(page_range)> 1:
            context['previous'] = page-1 if page-1 > 1 else 1
            context['next'] = page+1 if page+1 <= last_page else page
            context['last_page'] = last_page
        if request.htmx:
            return render(request,self.template_partial_name,context)
        return render(request,self.tempalte_name,context)

class EditSection(LoginRequiredMixin,TeacherRequiredMixin,QuizOwnerOrgAdminOwnerRequiredMixin,SectionQuizMixin,View):
    form_class = EditSectionForm
    template_name = "quizzes/partials/edit_section.html"
    def get(self,request,*args,**kwargs):
        section,quiz =  self.get_section(),self.get_quiz()
        root,_ = self.get_root_current_org()
        form = self.form_class(instance=section)
        context = {'form':form,'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id}
        return render(request,self.template_name,context)

    def post(self,request,*args,**kwargs):
        section,quiz =  self.get_section(),self.get_quiz()
        root,_ = self.get_root_current_org()
        form = self.form_class(request.POST,instance=section)
        if not form.is_valid():
            return render_template_inside_modal(request,self.template_name,{'form':form,'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id})

        config_fields = (
            "time_limit",
            "marks_per_question",
            "negative_marks_per_question",
        )
        changed_config_fields = [f for f in config_fields if f in form.changed_data]
        with transaction.atomic():
            current_section = form.save()
            # Set Quiz global config to null including time_limit, +ve and -ve marks
            if changed_config_fields:
                for field in changed_config_fields:
                    setattr(quiz, field, None)
                quiz.save(update_fields=changed_config_fields)

                # Set the same value for the rest of the section whose values are None.
                sibling_sections = Section.objects.filter(quiz_id=quiz.id).exclude(
                    pk=current_section.pk
                )
                for field in changed_config_fields:
                    if field == 'marks_per_section':
                        sibling_sections.filter(marks_per_section=None).update(
                        marks_per_section = current_section.marks_per_section,total_marks=(F('total_marks') * current_section.marks_per_section) / quiz.marks_per_question,
                    )
                    else:
                        sibling_sections.filter(**{field: None}).update(
                            **{field: getattr(current_section, field)}
                        )
        response = render(request,"quizzes/view_section.html#section-config",context={'section':section,'quiz':quiz})
        response['HX-Trigger'] = 'section-edited'
        return response

class AddQuestion(LoginRequiredMixin,TeacherRequiredMixin,QuizOwnerOrgAdminOwnerRequiredMixin,SectionQuizMixin,View):
    form_class = QuestionForm
    template_name= "quizzes/partials/add_question.html"

    def get(self,request,*args,**kwargs):
        section,quiz =  self.get_section(),self.get_quiz()
        root,_ = self.get_root_current_org()
        form = self.form_class()
        context = {'form':form,'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id}
        return render(request,self.template_name,context)

    def post(self,request,*args,**kwargs):
        section,quiz =  self.get_section(),self.get_quiz()
        root,_ = self.get_root_current_org()
        form = self.form_class(request.POST,request.FILES)
        if not form.is_valid():
            return render(request,self.template_name,{'form':form,'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id})
        question = form.save(commit=False)
        question.section_id = section.id
        question.created_by_id = request.user.id
        question.save()
        section.total_marks += quiz.marks_per_question
        quiz.version += QUIZ_VERSION_INCREMENT
        section.save(update_fields=['total_marks'])
        quiz.save(update_fields=['version'])
        response =  render(request,'quizzes/view_section.html#question',{'question':question,'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id})
        response['HX-Trigger'] = 'question-added'
        return response

class DeleteQuestion(LoginRequiredMixin,TeacherRequiredMixin,QuizOwnerOrgAdminOwnerRequiredMixin,QuestionSectionMixin,View):
    template_name = "quizzes/partials/delete_question.html"
    def get(self,request,*args,**kwargs):
        section,quiz =  self.get_section(),self.get_quiz()
        question = self.get_question()
        root,_ = self.get_root_current_org()
        context = {'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id,'question_id':question.id}
        return render(request,self.template_name,context)

    def post(self,request,*args,**kwargs):
        section,quiz =  self.get_section(),self.get_quiz()
        question = self.get_question()
        question.delete()
        if section.total_marks >= quiz.marks_per_question:
            section.total_marks -= quiz.marks_per_question
            section.save(update_fields=['total_marks'])
        quiz.version += QUIZ_VERSION_INCREMENT
        quiz.save(update_fields=['version'])
        response = HttpResponse()
        response['HX-Trigger'] = 'question-deleted'
        return response

class EditQuestion(LoginRequiredMixin,TeacherRequiredMixin,QuizOwnerOrgAdminOwnerRequiredMixin,QuestionSectionMixin,View):
    form_class = QuestionForm
    template_name = 'quizzes/partials/edit_question.html'
    def get(self,request,*args,**kwargs):
        section,quiz =  self.get_section(),self.get_quiz()
        question = self.get_question()
        root,_ = self.get_root_current_org()
        form = self.form_class(instance=question)
        context = {'form':form,'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id,'question_id':question.id}
        return render(request,self.template_name,context)

    def post(self,request,*args,**kwargs):
        section,quiz =  self.get_section(),self.get_quiz()
        question = self.get_question()
        root,_ = self.get_root_current_org()
        form = self.form_class(request.POST,request.FILES,instance=question)
        if not form.is_valid:
            return render(request,self.template_name,{'form':form,'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id,'question_id':question.id})
        question = form.save()
        response =  render(request,'quizzes/view_section.html#question-header',{'question':question})
        response['HX-Trigger'] = 'question-edited'
        return response

class AddOption(LoginRequiredMixin,TeacherRequiredMixin,QuizOwnerOrgAdminOwnerRequiredMixin,QuestionSectionMixin,View):
    form_class = OptionForm
    template_name= "quizzes/partials/add_option.html"
    def get(self,request,*args,**kwargs):
        section,quiz =  self.get_section(),self.get_quiz()
        question = self.get_question()
        root,_ = self.get_root_current_org()
        form = self.form_class()
        context = {'form':form,'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id,'question_id':question.id}
        return render(request,self.template_name,context)

    def post(self,request,*args,**kwargs):
        section,quiz =  self.get_section(),self.get_quiz()
        question = self.get_question()
        root,_ = self.get_root_current_org()
        form = self.form_class(request.POST)
        if not form.is_valid():
            return render(request,self.template_name,{'form':form,'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id,'question_id':question.id,})
        if form.cleaned_data['is_correct']:
            if Option.objects.filter(question_id=question.id,is_correct=True).exists():
                form.add_error(field='is_correct',error='You can only have one correct option.')
                return render(request,self.template_name,{'form':form,'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id,'question_id':question.id})
        option  = form.save(commit=False)
        option.question_id = question.id
        form.save()
        response = render(request,'quizzes/view_section.html#option',context={'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id,'question':question,'option':option})
        response['HX-Trigger'] = 'option-added'
        return response
    
class DeleteOption(LoginRequiredMixin,TeacherRequiredMixin,QuizOwnerOrgAdminOwnerRequiredMixin,OptionQuestionMixin,View):
    template_name = "quizzes/partials/delete_option.html"
    def get(self,request,*args,**kwargs):
        section,quiz =  self.get_section(),self.get_quiz()
        question,option = self.get_question(),self.get_option()
        root,_ = self.get_root_current_org()
        context = {'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id,'question_id':question.id,'option_id':option.id}
        return render(request,self.template_name,context)
    
    def post(self,request,*args,**kwargs):
        option = self.get_option()
        option.delete()
        response = HttpResponse()
        response['HX-Trigger'] = 'option-deleted'
        return response

class EditOption(LoginRequiredMixin,TeacherRequiredMixin,QuizOwnerOrgAdminOwnerRequiredMixin,OptionQuestionMixin,View):
    form_class = OptionForm
    template_name = 'quizzes/partials/edit_option.html'

    def get(self,request,*args,**kwargs):
        section,quiz =  self.get_section(),self.get_quiz()
        question,option = self.get_question(),self.get_option()
        root,_ = self.get_root_current_org()
        form = self.form_class(instance=option)
        context = {'form':form,'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id,'question_id':question.id,'option_id':option.id}
        return render(request,self.template_name,context)

    def post(self,request,*args,**kwargs):
        section,quiz =  self.get_section(),self.get_quiz()
        question,option = self.get_question(),self.get_option()
        root,_ = self.get_root_current_org()
        form = self.form_class(request.POST,instance=option)
        if not form.is_valid():
            return render(request,self.template_name,{'form':form,'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id,'question_id':question.id,'option_id':option.id})
        if form.cleaned_data['is_correct']:
            if Option.objects.filter(question_id=question.id,is_correct=True).exclude(id=option.id).exists():
                form.add_error(field='is_correct',error='You can only have one correct option.')
                return render_template_inside_modal(request,self.template_name,{'form':form,'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id,'question_id':question.id,'option_id':option.id})
        form.save()
        response = render(request,'quizzes/view_section.html#option',context={'org_id':root.id,'quiz_id':quiz.id,'section_id':section.id,'question':question,'option':option})
        response['HX-Trigger'] = 'option-edited'
        return response

class ViewOrphanQuizzes(LoginRequiredMixin,TeacherRequiredMixin,OrgMembershipRequiredMixin,View):
    def get(self,request,*args,**kwargs):
        root,_ = self.get_root_current_org()
        orphans = Quiz.objects.filter(membership=None,root_id=root.id)
        return render(request,"quizzes/partials/view_orphan_quizzes.html",{'orphan_quizzes':orphans,'org_id':root.id})

class ListClassroomsToAttachQuiz(LoginRequiredMixin,TeacherRequiredMixin,OrgMembershipRequiredMixin,QuizOrgMembershipRequired,View):
    def get(self,request,*args,**kwargs):
        root,_ = self.get_root_current_org()
        quiz,role = self.get_quiz(),self.get_role()

        classrooms = Classroom.objects.filter(parent__path__startswith=root.path).select_related('parent')
        if role not in [OrgUserType.ADMIN, OrgUserType.OWNER]:
            classrooms = classrooms.filter(Q(membership__user_id=request.user.id, membership__status='A') | Q(owner_id=request.user.id)).distinct()
        attached = QuizClassMembership.objects.filter(
            quiz_id=quiz.id,
            classroom_id=OuterRef('pk'),
        )

        classrooms = classrooms.annotate(
            is_attached=Exists(attached)
        ).filter(is_attached=False)

        hierarchies = generate_classroom_hierarchy(classrooms = classrooms)
        context = {'hierarchies':hierarchies,"org_id":root.id,"quiz_id":quiz.id}
        return render(request,"quizzes/partials/list_classrooms_to_attach_quiz.html",context=context)

class AttachQuiz(LoginRequiredMixin, TeacherRequiredMixin,QuizOrgMembershipRequired,ClassroomOwnerTeacherOrgAdminOwnerRequired,View):
    def post(self,request,*args,**kwargs):
        quiz = self.get_quiz()
        classroom = self.get_classroom()
        try: 
            QuizClassMembership.objects.create(quiz_id=quiz.id,classroom_id=classroom.id,created_by_id=request.user.id)
        except IntegrityError:
            return HttpResponse("<p class='text-center text-green-500'>This quiz is already attached to this classroom.</p>")
        users_id = get_classroom_users_ids(classroom=classroom,current_user_id=request.user.id)
        url_path = reverse('view-classroom-dashboard',kwargs={'slug':classroom.slug,'classroom_id':classroom.id})
        body = f"{request.user.get_full_name()} attached {quiz.title} to {classroom.name}"
        async_to_sync(create_send_notification_and_update_icon)(users_id=users_id,body=body,url_path=url_path,code="info")
        return HttpResponse(f"<p class='text-green-700 italic font-bold'>{quiz.title} is successfully attached to {classroom.name}</p>")

class DetachQuiz(LoginRequiredMixin, TeacherRequiredMixin,QuizClassroomRequiredMixin,ClassroomOwnerTeacherOrgAdminOwnerRequired,View):
    template_name = "quizzes/partials/detach_quiz.html"
    def get(self,request,*args,**kwargs):
        root,_ = self.get_root_current_org()
        classroom, quiz = self.get_classroom(),self.get_quiz()
        quiz_mem = get_object_or_404(QuizClassMembership,classroom_id=classroom.id,quiz_id=quiz.id)
        if Attempt.objects.filter(membership_id = quiz_mem.id,status = Attempt.Status.IN_PROGRESS).exists():
            return HttpResponse("<p class='text-center font-bold'>Someone from this classroom, is attempting the given quiz. You cannot detach it until the attempt is done.</p>")
        context = {'org_id':root.id,'quiz_id':quiz.id,'classroom_id':classroom.id,'classroom_name':classroom.name,'quiz_title':quiz.title}
        return render(request,self.template_name,context)

    def post(self,request,*args,**kwargs):
        classroom, quiz = self.get_classroom(),self.get_quiz()
        quiz_mem = get_object_or_404(QuizClassMembership,classroom_id=classroom.id,quiz_id=quiz.id)
        if Attempt.objects.filter(membership_id = quiz_mem.id,status = Attempt.Status.IN_PROGRESS).exists():
            return HttpResponse("<p class='text-center font-bold'>Someone from this classroom, is attempting the given quiz. You cannot detach it until the attempt is done.</p>")
        quiz_mem.delete()
        response = HttpResponse()
        response['HX-Trigger'] = 'quiz-detached'
        return response

class ViewQuizHistory(LoginRequiredMixin,TeacherRequiredMixin,OrgMembershipRequiredMixin,QuizOrgMembershipRequired,View):
    def get(self,request,*args,**kwargs):
        quiz = self.get_quiz()
        root,_ = self.get_root_current_org()
        snapshots = quiz.snapshots
        template = root.config.template()
        final = []
        for snap in snapshots:
            temp = {}
            for node in template:
                if node in snap:
                    temp[node] = snap[node]
            final.append(temp)

        return render(request,"quizzes/partials/view_quiz_history.html",{'snapshots':final})

class UnpublishQuiz(LoginRequiredMixin,TeacherRequiredMixin,QuizClassroomRequiredMixin,ClassroomOwnerTeacherOrgAdminOwnerRequired,View):
    template_name = "quizzes/partials/unpublish_quiz.html"
    def get(self,request,*args,**kwargs):
        root,_ = self.get_root_current_org()
        classroom, quiz = self.get_classroom(),self.get_quiz()
        quiz_mem = get_object_or_404(QuizClassMembership,classroom_id=classroom.id,quiz_id=quiz.id)
        if Attempt.objects.filter(membership_id = quiz_mem.id,status = Attempt.Status.IN_PROGRESS).exists():
            return HttpResponse("<p class='text-center font-bold'>Someone from this classroom, is attempting the given quiz. You cannot set it to unpublished until the attempt is done.</p>")
        return render(request,self.template_name,{'org_id':root.id,'classroom_id':classroom.id,'quiz_id':quiz.id,'quiz_title':quiz.title})
    
    def post(self,request,*args,**kwargs):
        root,_ = self.get_root_current_org()
        classroom, quiz = self.get_classroom(),self.get_quiz()
        quiz_mem = get_object_or_404(QuizClassMembership,classroom_id=classroom.id,quiz_id=quiz.id)
        if Attempt.objects.filter(membership_id = quiz_mem.id,status = Attempt.Status.IN_PROGRESS).exists():
            return HttpResponse("<p class='text-center font-bold'>Someone from this classroom, is attempting the given quiz. You cannot set it to unpublished until the attempt is done.</p>")
        quiz_mem.is_published = False
        quiz_mem.save(update_fields=["is_published"])
        response = render(request,'classes/classroom.html#quiz-membership',context = {'quiz_mem':quiz_mem,'org_id':root.id,'classroom_id':classroom.id,'quiz_id':quiz.id})
        response['HX-Trigger'] = 'quiz-unpublished'
        return response

class PublishQuiz(LoginRequiredMixin,TeacherRequiredMixin,QuizClassroomRequiredMixin,ClassroomOwnerTeacherOrgAdminOwnerRequired,View):
    template_name = "quizzes/partials/publish_quiz.html"
    def get(self,request,*args,**kwargs):
        root,_ = self.get_root_current_org()
        classroom, quiz = self.get_classroom(),self.get_quiz()
        return render(request,self.template_name,{'org_id':root.id,'classroom_id':classroom.id,'quiz_id':quiz.id,'quiz_title':quiz.title})
    
    def post(self,request,*args,**kwargs):
        root,_ = self.get_root_current_org()
        classroom, quiz = self.get_classroom(),self.get_quiz()
        quiz_mem = get_object_or_404(QuizClassMembership,classroom_id=classroom.id,quiz_id=quiz.id)
        quiz_mem.is_published = True
        quiz_mem.save(update_fields=["is_published"])
        users_id = get_classroom_users_ids(classroom=classroom,current_user_id=request.user.id)
        url_path = reverse('view-classroom-dashboard',kwargs={'slug':classroom.slug,'classroom_id':classroom.id})
        body = f"{request.user.get_full_name()} published {quiz.title} to {classroom.name}"
        async_to_sync(create_send_notification_and_update_icon)(users_id=users_id,body=body,url_path=url_path,code="info")
        response = render(request,'classes/classroom.html#quiz-membership',context = {'quiz_mem':quiz_mem,'org_id':root.id,'classroom_id':classroom.id})
        response['HX-Trigger'] = 'quiz-published'
        return response

class ViewQuizStudent(LoginRequiredMixin,StudentRequiredMixin,ClassroomMembershipRequired,QuizClassroomRequiredMixin,View):
    template_name = 'quizzes/view_quiz_student.html'
    template_partial_name = 'quizzes/view_quiz_student.html#view-quiz-student'
    def get(self,request,*args,**kwargs):
        quiz,classroom = self.get_quiz(),self.get_classroom()
        membership = get_object_or_404(QuizClassMembership,classroom_id=classroom.id,quiz_id=quiz.id)
        if Attempt.objects.filter(membership_id=membership.id,student_id=request.user.id).exists():
            return create_message_and_redirect(request,"You have already attempted this quiz.",url='quiz-results',url_kwargs={'quiz_id':quiz.id,'classroom_id':classroom.id},code="success")
        sections = (
            Section.objects.filter(quiz_id=quiz.id)
            .values('id', 'title', 'index','total_marks')
            .annotate(question_count=Count('question'))
            .order_by('index')
        )
        quiz_total_marks = get_quiz_total_marks(quiz_id=quiz.id)
        context = {'sections':sections,'quiz':quiz,'quiz_total_marks':quiz_total_marks}
        if request.htmx:
            return render(request,self.template_partial_name,context)
        return render(request,self.template_name,context=context)
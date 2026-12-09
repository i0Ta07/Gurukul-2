from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from apps.classes.mixins import ClassroomRequiredMixin
from apps.orgs.utils import OrgUserType
from apps.quizzes.models import Option, Question, Quiz, QuizClassMembership, Section
from config.utils import create_message_and_redirect
from apps.orgs.mixins import  OrgMembershipRequiredMixin, RootOrganizationMixin

class QuizRequiredMixin:
    def get_quiz(self):
        if not hasattr(self,"_quiz"):
            self._quiz = get_object_or_404(Quiz,pk= self.kwargs['quiz_id'])
        return self._quiz

class QuizOrgMembershipRequired(QuizRequiredMixin,RootOrganizationMixin):
    """Mixin that maps the quiz_id to the given org_id. Checks if the quiz belongs to the organization."""
    def dispatch(self, request, *args, **kwargs):
        root,_ = self.get_root_current_org()
        quiz = self.get_quiz()
        if quiz.root_id != root.id:
            return create_message_and_redirect(request,message="The given quiz does not belong to this organization", url="users-dashboard",code="error")
        return super().dispatch(request, *args, **kwargs)

class QuizOwnerOrgAdminOwnerRequiredMixin(OrgMembershipRequiredMixin,QuizOrgMembershipRequired):
    def dispatch(self, request, *args, **kwargs):
        role = self.get_role()
        quiz = self.get_quiz()
        if role not in [OrgUserType.ADMIN,OrgUserType.OWNER] and quiz.created_by_id != request.user.id:
            return HttpResponse("<p class='text-center font-bold text-gray-400'>You do not have permission to modify this quiz</p>",status=200)
        return super().dispatch(request, *args, **kwargs)

class QuizClassroomRequiredMixin(QuizRequiredMixin,ClassroomRequiredMixin):
    """Mixin that maps the quiz_id to the given classroom_id. Checks if the quiz belongs to the classroom."""
    def dispatch(self, request, *args, **kwargs):
        classroom = self.get_classroom()
        quiz = self.get_quiz()
        if not QuizClassMembership.objects.filter(classroom_id=classroom.id,quiz_id=quiz.id).exists():
            return create_message_and_redirect(request,message="The given quiz does not belong to this classroom", url="users-dashboard",code="error")
        return super().dispatch(request, *args, **kwargs)

class SectionRequiredMixin:
    def get_section(self):
        if not hasattr(self,"_section"):
            self._section = get_object_or_404(Section,pk=self.kwargs['section_id'])
        return self._section

class SectionQuizMixin(QuizOrgMembershipRequired,SectionRequiredMixin):
    """Mixin that maps the section_id to the given quiz_id. Checks if the section belongs to the quiz."""
    def dispatch(self, request, *args, **kwargs):
        quiz = self.get_quiz()
        section = self.get_section()
        if section.quiz_id != quiz.id:
            return create_message_and_redirect(request,message="The given section does not belong to this quiz", url="users-dashboard",code="error")
        return super().dispatch(request, *args, **kwargs)

class QuestionRequiredMixin:
    def get_question(self):
        if not hasattr(self,"_question"):
            self._question = get_object_or_404(Question,pk=self.kwargs['question_id'])
        return self._question

class QuestionSectionMixin(SectionQuizMixin,QuestionRequiredMixin):
    """Maps the question_id to section_id, to check if question belongs to the given section."""
    def dispatch(self, request, *args, **kwargs):
        section = self.get_section()
        question = self.get_question()
        if section.id != question.section_id:
            return create_message_and_redirect(request,message="The given question does not belong to this section", url="users-dashboard",code="error")
        return super().dispatch(request, *args, **kwargs)

class OptionRequiredMixin:
    def get_option(self):
        if not hasattr(self,"_option"):
            self._option = get_object_or_404(Option,pk=self.kwargs['option_id'])
        return self._option

class OptionQuestionMixin(QuestionSectionMixin,OptionRequiredMixin):
    """Maps the option_id with question_id, to check if the option belongs to the given question"""
    def dispatch(self, request, *args, **kwargs):
        option = self.get_option()
        question  =self.get_question()
        if question.id != option.question_id:
            return create_message_and_redirect(request,message="The given option does not belong to this question", url="users-dashboard",code="error")
        return super().dispatch(request, *args, **kwargs)
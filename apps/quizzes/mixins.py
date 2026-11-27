from django.shortcuts import get_object_or_404
from apps.quizzes.models import Quiz
from config.utils import create_message_and_redirect
from apps.orgs.mixins import  RootOrganizationMixin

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





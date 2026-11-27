from django.urls import path

from apps.quizzes.views import CreateQuizView,SearchQuizzesView

urlpatterns = [
    path('search/<int:org_id>',SearchQuizzesView.as_view(),name='search-quizzes'),
    path('create/<int:org_id>',CreateQuizView.as_view(),name='create-quiz'),


    ]
from django.urls import path

from apps.quizzes.views import ( CreateQuizView, EditSectionDescription,SearchQuizzesView,ViewQuiz,
    EditQuiz,AddSection,RenameSection,DeleteSection,MoveSection, ViewSection,
)

urlpatterns = [
    path('search/<int:org_id>',SearchQuizzesView.as_view(),name='search-quizzes'),
    path('create/<int:org_id>',CreateQuizView.as_view(),name='create-quiz'),
    path('view/<int:org_id>/<int:quiz_id>',ViewQuiz.as_view(),name='view-quiz'),
    path('edit/<int:org_id>/<int:quiz_id>',EditQuiz.as_view(),name='edit-quiz'),
    path('add/section/<int:org_id>/<int:quiz_id>',AddSection.as_view(),name='add-section'),
    path('rename/section/<int:org_id>/<int:quiz_id>/<int:section_id>',RenameSection.as_view(),name='rename-section'),
    path('delete/section/<int:org_id>/<int:quiz_id>/<int:section_id>',DeleteSection.as_view(),name='delete-section'),
    path('move/section/<int:org_id>/<int:quiz_id>/<int:section_id>',MoveSection.as_view(),name='move-section'),
    path('view/section/<int:org_id>/<int:quiz_id>/<int:section_id>/<int:page>',ViewSection.as_view(),name='view-section'),
    path('edit/section/description/<int:org_id>/<int:quiz_id>/<int:section_id>',EditSectionDescription.as_view(),name='edit-section-description'),
    ]
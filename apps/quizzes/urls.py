from django.urls import path

from apps.quizzes.views import ( CreateQuiz, DeleteOption, EditQuestion, EditSectionDescription,SearchQuizzes,ViewQuizTeacher,
    EditQuiz,AddSection,RenameSection,DeleteSection,MoveSection, ViewSection, AddQuestion, AddOption,DeleteQuestion, EditOption,
    ViewOrphanQuizzes, DeleteQuiz, ListClassroomsToAttachQuiz, AttachQuiz, DetachQuiz, ViewQuizHistory, UnpublishQuiz, PublishQuiz,
    ViewQuizStudent
)

urlpatterns = [
    path('search/<int:org_id>',SearchQuizzes.as_view(),name='search-quizzes'),
    path('create/<int:org_id>',CreateQuiz.as_view(),name='create-quiz'),
    path("view/orphans/<int:org_id>",ViewOrphanQuizzes.as_view(),name="view-orphan-quizzes"),
    path('view/teacher/<int:org_id>/<int:quiz_id>',ViewQuizTeacher.as_view(),name='view-quiz-teacher'),
    path('view/student/<int:classroom_id>/<int:quiz_id>',ViewQuizStudent.as_view(),name='view-quiz-student'),
    path('edit/<int:org_id>/<int:quiz_id>',EditQuiz.as_view(),name='edit-quiz'),
    path("view/history/<int:org_id>/<int:quiz_id>",ViewQuizHistory.as_view(),name="view-quiz-history"),
    path("list/classrooms/attach/quiz/<int:org_id>/<int:quiz_id>",ListClassroomsToAttachQuiz.as_view(),name="list-classrooms-to-attach-quiz"),
    path("attach/<int:org_id>/<int:classroom_id>/<int:quiz_id>",AttachQuiz.as_view(),name="attach-quiz"),
    path("detach/<int:org_id>/<int:classroom_id>/<int:quiz_id>",DetachQuiz.as_view(),name="detach-quiz"),
    path("unpublish/<int:org_id>/<int:classroom_id>/<int:quiz_id>",UnpublishQuiz.as_view(),name="unpublish-quiz"),
    path("publish/<int:org_id>/<int:classroom_id>/<int:quiz_id>",PublishQuiz.as_view(),name="publish-quiz"),
    path('delete/<int:org_id>/<int:quiz_id>',DeleteQuiz.as_view(),name='delete-quiz'),
    path('add/section/<int:org_id>/<int:quiz_id>',AddSection.as_view(),name='add-section'),
    path('rename/section/<int:org_id>/<int:quiz_id>/<int:section_id>',RenameSection.as_view(),name='rename-section'),
    path('delete/section/<int:org_id>/<int:quiz_id>/<int:section_id>',DeleteSection.as_view(),name='delete-section'),
    path('move/section/<int:org_id>/<int:quiz_id>/<int:section_id>',MoveSection.as_view(),name='move-section'),
    path('view/section/<int:org_id>/<int:quiz_id>/<int:section_id>/<int:page>',ViewSection.as_view(),name='view-section'),
    path('edit/section/description/<int:org_id>/<int:quiz_id>/<int:section_id>',EditSectionDescription.as_view(),name='edit-section-description'),
    path('add/question/<int:org_id>/<int:quiz_id>/<int:section_id>',AddQuestion.as_view(),name='add-question'),
    path('delete/question/<int:org_id>/<int:quiz_id>/<int:section_id>/<int:question_id>',DeleteQuestion.as_view(),name='delete-question'),
    path('edit/question/<int:org_id>/<int:quiz_id>/<int:section_id>/<int:question_id>',EditQuestion.as_view(),name='edit-question'),
    path('add/option/<int:org_id>/<int:quiz_id>/<int:section_id>/<int:question_id>',AddOption.as_view(),name='add-option'),
    path('delete/option/<int:org_id>/<int:quiz_id>/<int:section_id>/<int:question_id>/<int:option_id>',DeleteOption.as_view(),name='delete-option'),
    path('edit/option/<int:org_id>/<int:quiz_id>/<int:section_id>/<int:question_id>/<int:option_id>',EditOption.as_view(),name='edit-option'),

    ]
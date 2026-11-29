# Quizzes

## Workings

### Moving sections

Oh it was so difficult, First I started with making oob swaps of the elements that are being swapped. But that ran into collision since the swap happens sequestially. If we have 1-Aptitude <id:3> abd 2-Reasoning <id:5>. Now I will swap the section with id=5 with the section id=3 and I will swap the section with id=3 with id=5.

But the main problem was when I did <id:5> -> <id:3>, there was no <id:3> left to replace with <id:5>. Hence Collision.

Then I moved to swapping the  list after the swapped indexes. But there also we ran into problems. oob swaps the sections by mathcing the ID like 1-Aptitude and 2-Reasoning became 2-Aptitute and 1-Reasoning. But it never actually change the arrangement.

then our only option was to swap the whole section list.

Another way came to my mind, we can hx-target = current_section and swap it with other_section and we can make a out of band update to the other_section with the current section.

## Things to Remember

* .filter() creates a new QuerySet with an empty cache. Fitler does lazy evaluation and creates a blueprint of the query to execute. When you call list(), or uses(looping,slicing) it actually touches the DB.

    Therefore, Calling .filter(...) on an existing QuerySet does not filter already-loaded rows in memory. It constructs a new QuerySet that executes a separate SQL query when evaluated (for example, via .first()), adding extra database queries.
    Materializing sections = list(Model.objects.filter(...)) once and finding objects inside that same list via next(...) avoids extra SQL calls and ensures mutations hit the exact instances used for bulk_update and rendering.

* Fetching object through a separate query/filter produces a different object instance in memory than the item you would have gotten from the stored fitler list, even if both objects are the same, they will have different memory reference. Mutating an instance from a separate lookup does not automatically update a different instance stored inside the filter list.

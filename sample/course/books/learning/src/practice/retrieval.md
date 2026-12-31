# Practice that sticks

Reading a page twice feels like learning. Closing the page and trying to recall it is
what makes it last. This chapter is about the second habit.

## Retrieval practice

Each time you pull an idea back out of memory, you make the next recall easier. A quiz
you write for yourself counts; so does explaining the idea aloud to nobody.

> Try it now: without scrolling up, what was the first habit this chapter named?

<!-- @question id=first-habit kind=short
prompt: Without scrolling up, what was the first habit this chapter named?
-->

## Spacing it out

Recall works best when it is a little hard. Leave a gap between attempts, and make the gap
longer each time you succeed.

![A recall curve that drops between reviews and drops more slowly after each one](curve.svg)

| Attempt | Wait before the next one |
|---|---|
| 1 | one day |
| 2 | three days |
| 3 | a week |

## A worked example

A schedule is just data. Here is one as a list of waits, in days:

```toml
waits = [1, 3, 7, 14]
```

Use `waits[n]` after the `n`th success.

<!-- @question id=plan-reviews kind=exercise minutes=5 check=self
predict: How many of the four reviews do you expect to keep?
prompt: Write your own list of waits for one idea from this chapter, then
  put the first review in your calendar.
-->

The ikigai REPL answers the same way every time you ask it. Type this at its prompt:

```text
ikigai> source urn:iki:fn:toUpper recall
RECALL
[computed]
```

## What to try next

Pick one idea from today and plan when you will recall it again.

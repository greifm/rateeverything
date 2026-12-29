# RateEverything — Requirements

**Status:** Draft v0.2 · 2026-12-29  
**Changes:** v0.2 records answers to Q1–Q6 from v0.1. Remaining questions:
[open-questions.md](open-questions.md).

## Product statement

A public catalogue where users add things to rate, define shared rating
categories and rating systems, and rate items. Movies and cafes launch first;
more item types are expected.

## Functional requirements

| ID | Requirement |
| --- | --- |
| FR-1 | **Movies and cafes.** Any logged-in user can add a movie by name or a cafe by name and suburb, then rate it with an overall score plus scores for categories. |
| FR-2 | **Categories.** Any logged-in user can create a category ("subcategory") belonging to a subject (movie or cafe). Categories are shared across users. |
| FR-3 | **Rating systems.** Users can create rating systems available to all users. Each (subject, category) can have multiple rating systems, with the current user's system as the default. A system can be reused across categories or subjects. |
| FR-4 | **Rating scale.** Each rating system has a maximum of 100, 10, 5, or 3, starts at 0.00, and accepts at most two decimal places. A system is either a set of non-overlapping ranges, each with a description, or description-only. |
| FR-5 | **Summaries.** Any averaging or summarising of ratings normalises each score as score ÷ rating maximum. |
| FR-6 | **Access and accounts.** Anonymous visitors can read all public content. All writes require login. Use standard Django authentication with no email integration initially. Users can edit or remove their own content. The only privileged role is the Django superuser (the client). |
| FR-7 | **Location.** A user's country and optional state are private profile data; users may be outside Australia. Cafes in the user's state are shown first. The app must not infer location from IP address. |
| FR-8 | **Public data.** Public content includes items, categories, rating systems, ratings, usernames, and history. Personal details are never public; only usernames are. |
| FR-9 | **History and soft delete.** History of all changes is publicly visible, viewable per item and per user. All application model classes use an `is_deleted` flag for soft deletion. |
| FR-10 | **Future item types.** Additional subjects beyond movies and cafes are expected. |

## Non-functional requirements (draft)

| ID | Requirement |
| --- | --- |
| NFR-1 | **Privacy.** Only usernames are public; user location data stays private; location is never guessed from IP. |
| NFR-2 | **Data integrity.** Scores stay within 0..max at two-decimal precision; bands do not overlap; history is not silently rewritten or hard-deleted. |
| NFR-3 | **Extensibility.** Adding a subject type must not require redesigning rating, category, system, or history storage. |
| NFR-4 | **Public read access.** Reading public content requires no account. |

## Assumptions to validate

- A1: The UI is in English; location support is Australia-first with options for other countries.
- A2: Users edit or soft-delete only their own content; the superuser can edit anything.
- A3: No reporting/flagging workflow initially; the superuser moderates through Django admin.
- A4: Reviews/comments, social features, and notifications are not in the initial scope unless promoted.
- A5: "History of all changes" excludes private profile data. (Q11)

## Not requested for the initial release

Subject types beyond movies and cafes, free-text reviews/comments, social
features, notifications. Confirm if any should be promoted into scope.

## Glossary

- **Subject** — a type of thing being rated (movie, cafe, or a future type).
- **Item** — an individual movie, cafe, or other rateable thing.
- **Category** — the client's "subcategory"; a user-created criterion that
  belongs to a subject.
- **Rating system** — a reusable scale definition: maximum 100/10/5/3,
  starting at 0.00, with non-overlapping described ranges or description-only.
- **Rating** — a user's overall score and category scores for an item.
- **History** — the public record of all changes to public content.
- **Soft delete** — marking a record `is_deleted` instead of physically
  removing it.

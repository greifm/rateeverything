# RateEverything — Requirements

**Status:** Draft v0.4 · 2026-12-29  
**Changes:** v0.4 records answers to OQ-BANDS, OQ-OVERALL, and the versioning
part of OQ-SYSTEMS. Remaining questions use stable `OQ-*` IDs in
[open-questions.md](open-questions.md).

## Product statement

A public catalogue where users add things to rate, define shared rating
categories and rating systems, and rate items. Movies and cafes launch first;
each subject aligns with one public external database.

## Functional requirements

| ID | Requirement |
| --- | --- |
| FR-1 | **Items and names.** Any logged-in user can add a movie or cafe using a user-facing name string (e.g. "Jaws 1993", "Lisa Cafe, Brunswick"). Names must be unique; users may append qualifiers to create a distinct item (e.g. "Jaws 1993 Japanese"). Structured suburb/state fields for cafes are descoped for now. |
| FR-2 | **External alignment.** Each subject aligns with one publicly accessible external database. Each item stores a non-visible reference to its record in that database. |
| FR-3 | **Categories and primary.** Any logged-in user can create a category for a subject; categories are shared. A subject has zero or one primary category, which a user sets and can change. When a primary exists, its score is displayed as the overall score. When none exists, the weighted all-category summary is displayed as the overall. The weighted all-category summary excludes the primary category. |
| FR-4 | **Category weight.** Each category has a positive integer weight, default 1, maximum 1×10⁹, used when summarising categories. |
| FR-5 | **Rating systems and versions.** Users create rating systems available to all users and reusable across subjects and categories. Multiple systems can apply; for a given subject-item-category, the current user's last-used system is the default. The owner may edit ranges and descriptions but can never change the maximum. Each edit produces a displayed version `v{major}.{minor}`: minor for typo fixes, major for range changes and edits over 15 characters. Users default to the latest version but can freeze at a specific version. |
| FR-6 | **Scales.** Maximum is any positive integer; 100/10/5/3 are encouraged. A system starts at 0.00 and accepts at most two decimal places. Ranges cover 0..max without gaps; a value on a shared boundary belongs to the upper range (e.g. 4.00 falls in 4–6), and the final range includes max. Alternatively, one description covers 0..max. |
| FR-7 | **Summaries.** Summaries normalise each score as score ÷ maximum and apply category weights. |
| FR-8 | **Access and accounts.** Anonymous visitors can read all public content; all writes require login. Use standard Django authentication with no email integration initially. Users edit or remove their own content. The only privileged role is the Django superuser. |
| FR-9 | **User location.** A user's country and optional state are private profile data; the app must not infer location from IP. Cafe suburb selection is descoped for now (see OQ-STATE). |
| FR-10 | **Public data.** Public content includes items, categories, rating systems, ratings, usernames, and history. Only usernames are public; personal details are not. |
| FR-11 | **History and soft delete.** History of all changes is publicly visible, per item and per user. Every application model has an `is_deleted` flag. Soft-deleted records are no longer visible to the public, and only the Django superuser can restore them. Built-in Django models keep their own deletion behaviour and are not given `is_deleted`. |
| FR-12 | **Future subjects.** Additional subjects beyond movies and cafes are expected. |

## Non-functional requirements (draft)

| ID | Requirement |
| --- | --- |
| NFR-1 | **Privacy.** Only usernames are public; user location data stays private; public history must not expose private profile fields. |
| NFR-2 | **Data integrity.** Scores stay within 0..max at two-decimal precision; ranges have no gaps; a rating system's maximum is immutable; history is not silently rewritten or hard-deleted. |
| NFR-3 | **Extensibility.** Adding a subject type must not require redesigning rating, category, system, or history storage. |
| NFR-4 | **Public read access.** Reading public content requires no account. |

## Assumptions to validate

- A1: The UI is in English.
- A2: Users edit or soft-delete only their own content; only the superuser can restore soft-deleted records; the superuser can edit anything.
- A3: No reporting/flagging workflow initially; the superuser moderates through Django admin.
- A4: Reviews/comments, social features, and notifications are not in the initial scope unless promoted.

## Not requested for the initial release

Structured cafe suburb selection, subject types beyond movies and cafes,
free-text reviews/comments, social features, notifications.

## Glossary

- **Subject** — a type of thing being rated (movie, cafe, or a future type).
- **Item** — an individual movie, cafe, or other rateable thing, with a unique
  user-facing name.
- **Category** — the client's "subcategory"; a shared, user-created criterion
  belonging to a subject.
- **Primary category** — the optional category flagged in the backend whose
  score is displayed as the overall score.
- **Weight** — a positive integer on a category (default 1, max 1×10⁹) used in
  summaries.
- **Rating system** — a reusable, versioned scale definition: positive integer
  maximum, start 0.00, and described ranges or one description covering 0..max.
- **External reference** — the non-visible link from an item to its record in
  the subject's external database.
- **Rating** — a user's score for an item and its categories.
- **History** — the public record of all changes to public content.
- **Soft delete** — marking an application record `is_deleted`; public views
  hide it and only the superuser can restore it.

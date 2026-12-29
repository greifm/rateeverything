# RateEverything — Requirements

**Status:** Draft v0.1 · 2026-12-29  
**Source:** Client brief, 2026-12-29  
**Open questions:** [open-questions.md](open-questions.md)

## Product statement

A public catalogue where users add things to rate, define their own rating
categories and rating systems, and rate items. Movies and cafes are the first
two item types; more are expected.

## Confirmed requirements

| ID | Requirement |
| --- | --- |
| FR-1 | **Movies.** Users can add a movie by name and rate it with an overall score plus scores for chosen categories. |
| FR-2 | **Cafes.** Users can add a cafe by name and suburb and rate it using the same model as movies. The cafe's state is recorded privately to narrow suburb choices. |
| FR-3 | **User-defined categories.** Users can create rating categories ("subcategories") for the things they rate. |
| FR-4 | **User-defined rating systems.** Users can create rating systems visible to other users, expressed either as ranges with a description for each range, or as a description only. |
| FR-5 | **Scales and precision.** Numeric ratings are out of 100, 10, 5, or 3 and accept two decimal places. |
| FR-6 | **Public data.** Items, categories, rating systems, ratings, and their history are publicly visible. Only usernames are public; personal details are not. |
| FR-7 | **History.** Rating history is retained and publicly visible. |
| FR-8 | **Good faith.** Users are expected to act in good faith. |
| FR-9 | **Future item types.** Additional things to rate are expected beyond movies and cafes. |

## Non-functional requirements (draft)

| ID | Requirement |
| --- | --- |
| NFR-1 | **Privacy.** Personal details and cafe state are never exposed publicly. |
| NFR-2 | **Data integrity.** Ratings must conform to the chosen scale and two-decimal precision; history must not be silently overwritten or deleted. |
| NFR-3 | **Extensibility.** Adding an item type must not require redesigning rating, category, rating-system, or history storage. |
| NFR-4 | **Public read access.** Reading public content requires no account. |

## Assumptions to validate

- A1: State and suburb data are Australian, and the UI is in English.
- A2: "Out of N" means 0 ≤ rating ≤ N inclusive; two decimal places is a maximum precision, not a fixed display format. (Q3)
- A3: Anonymous visitors can read all public content; writes require an account. (Q4)
- A4: "History" means successive published rating versions. (Q6)

## Not requested for the initial release (assumed excluded)

Item types beyond movies and cafes, free-text reviews/comments, social
features, notifications. Confirm if any should be promoted into scope.

## Glossary

- **Item** — a movie, cafe, or future thing being rated.
- **Category** — the client's "subcategory"; a criterion a user rates.
- **Rating system** — a scale definition (100/10/5/3) with either range
  descriptions or a single description.
- **Rating** — a user's overall score and category scores for an item.
- **History** — the public record of rating revisions; exact scope in Q6.

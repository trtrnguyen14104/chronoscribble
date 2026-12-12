# 09 — Languages and extended learning

## Four language settings

`uiLang` controls the interface. New workspaces default to English (`en`) and save subsequent user choices with the workspace. `sourceLang` is metadata with `vi`, `en`, `mixed`, or `unknown`. `outputLang` requests Vietnamese, English, or automatic language for extraction. `displayLang` selects preferred scene text. Extraction `lang` is Vietnamese or English for each summary.

Interface changes leave documents and model calls untouched. Output language changes apply to new jobs. Changing scene display language creates a preview and, when saved, a new version. Missing localized content falls back to the original preferred content with a badge.

## Names, aliases, and labels

Keep the familiar form of technical terms, proper nouns, and acronyms. Store Vietnamese and English names where suitable. Record provenance and acceptance for localized aliases. Machine-generated translations remain candidates until reviewed. Preserve accents in content. Search can index accent-free forms separately.

Types and origins use English enum values and the UI localizes their labels. Freeform labels use their own localized map. If no translation exists, show the original label and a badge. Preserve custom meaning, direction, and type.

`sourceLang` and extraction `lang` remain independent, so Vietnamese output from an English source retains accurate metadata. The application also checks explicit `outputLang`. The enum alone permits either language. Concept names are independent of interface language.

## Notes and learning gaps in P1

A revisioned UserNote holds user-authored text or safe Markdown. Learners can privately mark a concept or passage as needing more material. This leaves canonical concept status unchanged.

`mentioned_only` and `explained` describe the presence of explanations with provenance. A learner's understanding has a separate state.

## P2 quiz boundaries

Quiz routes are inactive in P1. P2 contracts use accepted canonical data and scene snapshots. Code templates generate basic questions. User-written questions are marked user-authored and require provenance when scored for knowledge. [Quiz OpenAPI](../../packages/contracts/quiz.openapi.json) · [Quiz schema](../../packages/contracts/quiz.schema.json).

Eligibility applies to the specific content or relation being asked about. Require accepted concept content or a relation claim, an accessible source, valid exact or normalized evidence, the right scope, and no contradiction or rejection. Inferred claims are ineligible by default. Mentioned-only concepts are ineligible for definition and mechanism questions. An accepted relation may still support “Which model does MQTT use?” when the passage says nothing about how Pub/Sub works. New questions default to eligible active revisions. Using superseded sources requires explicit policy. QuizVersion snapshots stay frozen after graph changes.

## P2 model and behavior

| Entity | Contract |
|---|---|
| Quiz | notebookId, scope, title, currentVersionId, revision |
| QuizVersion | Immutable version, inputGraphRevision, sourceRevisionIds, question IDs, policyVersion |
| QuestionPrivate | prompt, type, options, correctOptionIds, explanation, evidenceIds, conceptIds/relationIds, and template-defined difficulty |
| QuestionPublic | id, prompt, type, options, and media snapshot with no answers, explanation, or ID-based answer cues |
| Attempt | local_owner, quizVersionId, startedAt, answers, submittedAt, and immutable scoring result |
| LearningState | conceptId and actor, unclear/learning/understood/review, updatedAt, optional nextReviewAt |

Initial types are `single_choice` and `diagram_label_choice`. Correct options come from accepted data. Distractors are distinct concepts with comparable roles and context, excluding aliases and any other source-supported correct answers. Omit a question and report why if there are too few valid distractors. Diagram questions use a separate scene that keeps correct labels out of pre-submit alt text and metadata.

Shuffle options while keeping scoring keys on the local server. Public GET excludes `correctOptionIds`. This separation prevents accidental UI disclosure on a device controlled by the learner. An idempotent submit scores an attempt once and preserves its history.

After submission, show the snapshot's answers, explanations, and sources. Learners can report a faulty question. Marking a question invalid leaves prior scores intact. Adjustments require a revision and reason, and statistics separate raw and adjusted scores. Source deletion invalidates questions with sensitive content and redacts dependent snapshots. Purged quotations must not remain in explanations.

Code-template generation uses a short transaction with `inputGraphRevision`. If verified content is insufficient, return `INSUFFICIENT_VERIFIED_CONTENT` or generate fewer questions with user consent and a warning. The authoring view can GET answer-bearing versions. Play uses public DTOs. An `in_progress` attempt can update answers with If-Match. Submit locks it, scores it within [0,maxScore], and gives unanswered items zero. Terminal attempts cannot be edited or resubmitted. Create LearningState at revision 1 when a concept enters P2 or is migrated. PUT checks If-Match. This profile is single-user and local.

## Review and on-demand translation

Spaced repetition and free-form grading are outside the basic quiz. Each needs a separate algorithm and quality contract. LearningState changes through user action or attempt results with a versioned rule. Opening a diagram alone leaves mastery unchanged.

On-demand translation in P2 is a separate versioned task with a schema, source content revision, and review. Interface toggles do not call a model. To retain the extraction-only constraint, rerun extraction in the other output language on the same source and review identity mapping. Similar names alone cannot attach a translation to a canonical concept.

## Acceptance

P1 uses T-18, T-27, and QA-06. P2 T-25 covers accepted, pending, inferred, mentioned-only, and missing-source fixtures. Verify answer-free public DTOs, distinct distractors, immutable attempts, stale sources, redaction, and invalid-question reports. P2 depends on evidence gate G-04.

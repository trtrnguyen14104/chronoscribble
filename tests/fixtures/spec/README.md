# Fixtures and what they verify

Fixtures use synthetic data, including fixed example UUIDs. The application generates new UUIDs in production. The Vietnamese and English extraction fixtures use the same Vietnamese source so tests can distinguish outputLang from sourceLang.

| File                                       | Expected behavior                                                                                                              |
| ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------ |
| extraction-vi.valid.json                   | Valid schema and structure, with source text from the graph-mqtt fixture                                                       |
| extraction-en.valid.json                   | Valid shape with English summaries and labels and original Vietnamese quotations                                               |
| extraction-empty.valid.json                | Empty arrays are valid when there are no concepts                                                                              |
| extraction-stated-no-evidence.invalid.json | Schema rejects a stated claim without an evidence quotation                                                                    |
| graph-mqtt.valid.json                      | Valid shape and fixture invariants. Pub/Sub remains mentioned_only                                                             |
| graph-dangling.domain-invalid.json         | Valid shape but invalid domain data because an endpoint is missing                                                             |
| graph-fabricated-quote.domain-invalid.json | Valid shape but invalid domain data because quote, offset, and source do not match                                             |
| graph-historical-scene.valid.json          | A historical scene remains readable after a canonical relation is removed. Live graph references still require valid endpoints |
| identity-cases.json                        | Pairs that must remain distinct or go to review. Search keys offer candidates only                                             |
| quiz-version.valid.json                    | Valid P2 QuizVersion shape                                                                                                     |
| quiz-question-public.valid.json            | Public P2 DTO omits answers and explanations                                                                                   |
| quiz-question-answer-leak.invalid.json     | Public schema rejects correctOptionIds                                                                                         |
| validation-cases.json                      | Expected fixture outcomes used by the checker                                                                                  |

Accepted evidence in a fixture represents synthetic review. Font and template names are version markers. Use real PDFs and renderer-generated SVG and PNG baselines to verify the product and its visual output.

The quiz fixture asks about an accepted relation and leaves the definition of Pub/Sub out of scope. Distractors test shape and the public/private boundary. Production distractor quality requires T-25 and human review.

`semantic-gold.json` has 16 authored Vietnamese and English records with separate development and hold-out topics. Rows label the source sentence, main idea, region and any additional ideas beyond sentence granularity. Edges express directed relations except symmetric comparisons. The benchmark renders the two-column PDF cases from their authored rows.

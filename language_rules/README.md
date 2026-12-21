# Language Rules (Future Placeholder)

This directory is intentionally empty except for README notes. No fake rules or fabricated dictionaries are included in the MVP.

Add verified, official language rule files under the corresponding subfolder:

- `telugu/` (`te`)
- `bengali/` (`bn`)
- `hindi/` (`hi`)
- `assamese/` (`as`)

## Suggested Future File Formats

When department-approved style guides or rule PDFs become available, place structured rule files here (e.g., `terminology.json`, `spelling.json`, or `rules.json`). A sample future schema for a terminology/rule entry:

- `pattern` or `source`: exact text or regex to flag
- `replacement`: suggested correction
- `issue_type`: one of `spelling`, `grammar`, `punctuation`, `terminology`, `formatting`
- `explanation`: short reviewer-facing explanation citing the official guideline
- `source_doc`: reference to the approved government PDF/style guide

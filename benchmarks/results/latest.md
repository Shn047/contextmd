# Benchmark results

Generated 2026-12-26 14:25 UTC on macOS-26.6.1-arm64-arm-64bit (arm64, 8 CPUs), Python 3.12.16. Tokenizer: cl100k_base. Network guard on: True.

Versions: pdfplumber 0.11.11, pdfminer.six 20260107, python-docx 1.2.0, pypdf 7.4.2, markitdown 0.1.10, mammoth 1.13.1, tiktoken 0.14.0.

Columns: facts found / expected; values found more than once; table rows with label and values on one line; sentence order; warnings detected / expected (and false alarms); repeated headers left; tokens / median time.

| Fixture | Tool | Result | Facts | Dup. | Rows | Order | Warnings | Headers left | Tokens / time |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| report.pdf | pypdf | ok | 19/19 | 0 | 3/3 | – | none | 4 | 179 / 2.3 ms |
| report.pdf | markitdown | ok | 19/19 | 0 | 3/3 | – | none | 4 | 205 / 16.9 ms |
| report.pdf | contextmd | ok | 19/19 | 0 | 3/3 | – | 1/1 | 4 | 214 / 12.5 ms |
| report.pdf | contextmd-cleaned | ok | 19/19 | 0 | 3/3 | – | 1/1 | 0 | 150 / 12.4 ms |
| simple.pdf | pypdf | ok | 4/4 | 0 | – | – | none | – | 109 / 0.7 ms |
| simple.pdf | markitdown | ok | 4/4 | 0 | – | – | none | – | 109 / 15.0 ms |
| simple.pdf | contextmd | ok | 4/4 | 0 | – | – | 0/0 | – | 106 / 7.0 ms |
| simple.pdf | contextmd-cleaned | ok | 4/4 | 0 | – | – | 0/0 | – | 106 / 7.5 ms |
| repeated-body.pdf | pypdf | ok | 4/4 | 0 | – | – | none | 4 | 108 / 1.6 ms |
| repeated-body.pdf | markitdown | ok | 4/4 | 0 | – | – | none | 4 | 111 / 19.0 ms |
| repeated-body.pdf | contextmd | ok | 4/4 | 0 | – | – | 0/0 | 4 | 108 / 8.6 ms |
| repeated-body.pdf | contextmd-cleaned | ok | 4/4 | 0 | – | – | 0/0 | 0 | 96 / 8.7 ms |
| two-column.pdf | pypdf | ok | 24/24 | 0 | – | yes | none | – | 456 / 1.9 ms |
| two-column.pdf | markitdown | ok | 24/24 | 0 | – | NO | none | – | 456 / 43.1 ms |
| two-column.pdf | contextmd | ok | 24/24 | 0 | – | yes | 1/1 | – | 432 / 25.4 ms |
| two-column.pdf | contextmd-cleaned | ok | 24/24 | 0 | – | yes | 1/1 | – | 432 / 25.4 ms |
| two-column-aligned.pdf | pypdf | ok | 24/24 | 0 | – | yes | none | – | 456 / 1.8 ms |
| two-column-aligned.pdf | markitdown | ok | 24/24 | 0 | – | NO | none | – | 456 / 44.4 ms |
| two-column-aligned.pdf | contextmd | ok | 24/24 | 0 | – | yes | 1/1 | – | 432 / 27.0 ms |
| two-column-aligned.pdf | contextmd-cleaned | ok | 24/24 | 0 | – | yes | 1/1 | – | 432 / 26.7 ms |
| mixed.pdf | pypdf | ok | 1/1 | 0 | – | – | none | – | 16 / 0.5 ms |
| mixed.pdf | markitdown | ok | 1/1 | 0 | – | – | none | – | 16 / 7.6 ms |
| mixed.pdf | contextmd | ok | 1/1 | 0 | – | – | 1/1 | – | 16 / 1.9 ms |
| mixed.pdf | contextmd-cleaned | ok | 1/1 | 0 | – | – | 1/1 | – | 16 / 1.8 ms |
| scanned.pdf | pypdf | ok | – | 0 | – | – | none | – | 1 / 0.8 ms |
| scanned.pdf | markitdown | ok | – | 0 | – | – | none | – | 0 / 6.2 ms |
| scanned.pdf | contextmd | ok | – | 0 | – | – | 2/2 | – | 24 / 2.3 ms |
| scanned.pdf | contextmd-cleaned | ok | – | 0 | – | – | 2/2 | – | 24 / 1.9 ms |
| blank.pdf | pypdf | ok | – | 0 | – | – | none | – | 0 / 0.3 ms |
| blank.pdf | markitdown | ok | – | 0 | – | – | none | – | 0 / 6.1 ms |
| blank.pdf | contextmd | ok | – | 0 | – | – | 2/2 | – | 0 / 0.6 ms |
| blank.pdf | contextmd-cleaned | ok | – | 0 | – | – | 2/2 | – | 0 / 0.6 ms |
| long.pdf | pypdf | ok | – | 0 | – | – | none | – | 55080 / 137.9 ms |
| long.pdf | markitdown | ok | – | 0 | – | – | none | – | 55169 / 4838.8 ms |
| long.pdf | contextmd | ok | – | 0 | – | – | 0/0 | – | 52920 / 3331.2 ms |
| long.pdf | contextmd-cleaned | ok | – | 0 | – | – | 0/0 | – | 52920 / 3384.4 ms |
| encrypted.pdf | pypdf | refused (FileNotDecryptedError) |  |  |  |  |  |  |  |
| encrypted.pdf | markitdown | refused (FileConversionException) |  |  |  |  |  |  |  |
| encrypted.pdf | contextmd | refused (PDF_ENCRYPTED) |  |  |  |  |  |  |  |
| encrypted.pdf | contextmd-cleaned | refused (PDF_ENCRYPTED) |  |  |  |  |  |  |  |
| basic.docx | pypdf | n/a |  |  |  |  |  |  |  |
| basic.docx | markitdown | ok | 18/18 | 0 | 2/2 | – | none | – | 155 / 102.8 ms |
| basic.docx | contextmd | ok | 18/18 | 0 | 2/2 | – | 0/0 | – | 135 / 11.7 ms |
| basic.docx | contextmd-cleaned | ok | 18/18 | 0 | 2/2 | – | 0/0 | – | 135 / 11.8 ms |
| sections.docx | pypdf | n/a |  |  |  |  |  |  |  |
| sections.docx | markitdown | ok | 9/9 | 0 | 2/2 | – | none | – | 68 / 102.0 ms |
| sections.docx | contextmd | ok | 9/9 | 0 | 2/2 | – | 0/0 | – | 63 / 7.1 ms |
| sections.docx | contextmd-cleaned | ok | 9/9 | 0 | 2/2 | – | 0/0 | – | 63 / 6.8 ms |
| hard.docx | pypdf | n/a |  |  |  |  |  |  |  |
| hard.docx | markitdown | ok | 7/7 | 0 | – | – | none | – | 88 / 105.8 ms |
| hard.docx | contextmd | ok | 7/7 | 0 | – | – | 4/4 | – | 75 / 7.6 ms |
| hard.docx | contextmd-cleaned | ok | 7/7 | 0 | – | – | 4/4 | – | 75 / 7.4 ms |
| encrypted.docx | pypdf | n/a |  |  |  |  |  |  |  |
| encrypted.docx | markitdown | refused (FileConversionException) |  |  |  |  |  |  |  |
| encrypted.docx | contextmd | refused (DOCX_ENCRYPTED) |  |  |  |  |  |  |  |
| encrypted.docx | contextmd-cleaned | refused (DOCX_ENCRYPTED) |  |  |  |  |  |  |  |
| legacy.doc | pypdf | n/a |  |  |  |  |  |  |  |
| legacy.doc | markitdown | n/a |  |  |  |  |  |  |  |
| legacy.doc | contextmd | refused (LEGACY_DOC) |  |  |  |  |  |  |  |
| legacy.doc | contextmd-cleaned | refused (LEGACY_DOC) |  |  |  |  |  |  |  |

## Missing or duplicated facts


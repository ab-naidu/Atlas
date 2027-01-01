# Atlas Caliper maintenance

For every project change, update [DEVELOPMENT.md](DEVELOPMENT.md) in the same change set. Keep the filename exactly as shown. Add a dated entry under **Activity log** with the five labels used by the latest entry. Describe the affected runtime roles and what each does, the information passed between them, where it lives and for how long, and the evidence you checked. Explicitly mention unchanged context or storage for changes that leave them intact. Update the matching onboarding or architecture section when behavior changes.

Preserve older entries. Keep private project files, keys, customer content and raw model conversations out of the developer guide. Distinguish local test results from measured competition runs. Check the staged change with `python scripts/check_kt.py --staged` before each commit. Run the relevant tests described in the guide.

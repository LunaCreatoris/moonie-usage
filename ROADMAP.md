# Roadmap

What is deferred, and why. Each item says what it is and the reason it waits.

## Planned

- **The Moonie mark** in `wiki/guide/mark.svg`: provided by the user (see decision D4).
- **The 1.0.0 release**: tag `v1.0.0`, date the `Unreleased` section and set the guide's status to `Version 1.0.0`,
  once the user validates the move to the new name.

### Minor

- **Helpers of a CLI that answered, on Windows**: a job object would let them be stopped once the CLI exits; until
  then only a timeout stops them there, as a process id can be reused at once (decision D7).

- **The plan name**, if Claude Code's `/usage` stream gives it again: dropped with the Agent SDK (decision D5).
- **Model-scoped limits from the status line**, once Claude Code passes them to the status-line command: until then a
  status-line reading shows the five-hour and weekly windows only (decision D6).
- **Labels for new limit kinds**: a `kind` this version does not know is left out and named; each new documented kind
  needs its label in the 24 locales.

- **A plugin icon** for `claude plugin validate`'s plugin directory warning (a square PNG): waits for a decision, as
  the marks are SVG only.

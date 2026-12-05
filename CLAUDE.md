# CLAUDE.md — harmflow-site

> Repo-specific guidance for the harmflow-site repository. Specifications, ADRs, and architecture live in a private
> repository, which this one never cites (see "Public repository").

---

## Public repository

This repository is **public**, history and issues included. Never write personal identifiers into a file here —
task-manager project or task IDs, account IDs, personal e-mail addresses — nor secrets or unannounced work.
Personal workflow guidance lives in an untracked `CLAUDE.md` outside the clone.

The site never names a person as HarmFlow's owner, author, or copyright holder — not on a page, in its metadata, or in
a file it serves. HarmFlow is both the app and the company: the copyright and the trademark are HarmFlow's.

Never cite a record of the private documentation repository — a specification, ADR, or decision — by ID, link, or
path, and never reference its issues, in files, commits, issues, or pull requests. Describe the behavior in plain
words; a neutral term such as "the specification" or "a decision" is fine. The private documentation links the public
issue or pull request, never the reverse.

## What the website may say

The site describes only what is already public about HarmFlow. A page describes a feature only once `harmflow-app`'s
public code holds it, and no page states a price, a release date or a time frame for one, an iPad app, or what the
store edition includes. A pull request that describes a feature names the public code, or the merged pull request,
that holds it, so the review can check the claim.

The site's checks catch the common phrasings of a price, a release date, and the iPad, in every language
(`check_public_claims` in `.github/scripts/check-site.py`); what the store edition includes is the review's alone. The
check is the floor, not the whole rule: the review reads every pull request against this section.

## Issues

Code work for this repo is an issue in `harmflow/harmflow-site`; pass `--repo harmflow/harmflow-site` to `gh`.

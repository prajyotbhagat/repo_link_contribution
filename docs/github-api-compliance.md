# GitHub API and data-use compliance

RepoRadar accesses only GitHub's documented APIs using a GitHub App installation
token. The crawler identifies itself with a User-Agent, sends the current API
version header, observes rate-limit responses, and does not scrape GitHub HTML.

We store public repository metadata, README content, issue metadata and derived
scores only to provide discovery and learning-guide features. We do not store
GitHub credentials, installation tokens, private repositories outside an app
installation's granted repository selection, or data obtained through an API
endpoint whose permissions do not permit it.

Before production launch, the operator must review and follow the current
[GitHub Terms of Service](https://docs.github.com/en/site-policy/github-terms/github-terms-of-service),
[GitHub API Terms](https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features),
and the terms and privacy requirements applicable to the selected GitHub App
permissions. The app must request only **Metadata: read**, **Contents: read**,
and **Issues: read** for crawling. Retention and deletion requests are handled
as described in the privacy policy.

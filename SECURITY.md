# Security

Please report problems privately through **Security > Report a vulnerability** on GitHub, not in a public issue.

What OpenFields does to protect documents:

- It listens on your computer only, unless you set a password and choose to share it.
- Documents go to the model server you configure and nowhere else. There is no telemetry.
- With a password set, nothing but the sign-in page opens without it. Sessions end after a week, when
  you sign out, or when OpenFields restarts. After 10 wrong passwords in a minute from one
  address, sign-in pauses for that address, and guesses from many addresses
  are slowed down together.
- It checks where requests come from, so other websites open in your browser cannot use it.
- API keys are stored as hashes and work for one project only.
- Files sent to the API are deleted once processed. Results are removed after 24 hours.
- PDF text that a reader cannot see is ignored, because it could be used to feed the model false values.

- API callers only get values found in the document they sent, never text from your examples.

That last protection is strong but not absolute: someone with an API key could still coax a few bits
of information out of a model that has seen your examples. If you do not trust the callers, publish
without examples.

What it does not do: encrypt the data folder, provide separate user accounts, or add HTTPS. Use disk
encryption, and put a reverse proxy with HTTPS in front if you share it beyond a trusted network.

A document can still contain visible text written to mislead a model. Check flagged values, and do not
connect payments to the API without a review step.

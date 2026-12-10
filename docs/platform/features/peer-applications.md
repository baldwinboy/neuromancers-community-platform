# Peer applications

## What this feature does

A authenticated user can submit one care provider application through the
`care-provider-application` page. Answers are stored only in
`PeerApplicationSubmission` rows. Approval is one-way and creates an immutable
audit snapshot. Admins can reject, unreject, and request clarification through
a tracked one-question-at-a-time chain.

## How it works

- The application page is a generic `core.ConfigurableFormPage`.
- Its `submission_handler` is `peer_application`.
- The handler calls `peers.submissions.record_initial_application`.
- One application per user is enforced with a database uniqueness rule and a
  row lock during submission.
- Approved applications are hidden from the default admin queue and retained
  for audit.
- Rejected applications are hidden by default and shown by the "Rejected only"
  filter.
- Admins ask one question at a time with the "Ask a question" action.
- Applicants see the full question/answer chain and answer through an action
  form. Answering creates a clarification submission and returns the
  application to pending.
- Reading the approval notification sets `acknowledged_at`.

## How to use it

### Applicant

1. Sign in.
2. Open `care-provider-application`.
3. Complete and submit the form once.
4. If asked a question, read the chain and submit an answer.
5. Wait for the approval or rejection notification.

### Admin

1. Open Peer applications in the Wagtail admin.
2. Approve or reject selected applications.
3. Use "Rejected only" to review rejected applications.
4. Use "Unreject to pending" or "Unreject to additional information".
5. Use "Ask a question" on exactly one selected application.
6. Manage Peer and Verified status from the Peer profiles list.

## Manual end-to-end verification

Run this after seeding a local database.

- [ ] Anonymous user opening `care-provider-application` is redirected to login.
- [ ] Approved peer opening `care-provider-application` is redirected to the dashboard.
- [ ] A new member sees the application form.
- [ ] Submitting the form creates exactly one application and one initial submission.
- [ ] Submitting a second application is refused.
- [ ] Pending applicant sees the pending section.
- [ ] Admin selects one application and asks one question.
- [ ] Applicant sees the question chain and submits an answer.
- [ ] Answering creates a clarification submission and returns the application to pending.
- [ ] Admin cannot open a second question while one is unanswered.
- [ ] Admin approves the application.
- [ ] Approval creates one append-only audit row containing submission and question chains.
- [ ] Approved application disappears from the default application list.
- [ ] Reading the approval notification sets `acknowledged_at`.
- [ ] Rejected application disappears from the default list.
- [ ] "Rejected only" filter shows rejected applications.
- [ ] Unreject to pending works and never moves directly to approved.
- [ ] Unreject to additional information requires an open question.
- [ ] Grant/revoke Peer status works from the Peer profiles list without an application.
- [ ] Verify/unverify works and is audited.
- [ ] `manage-sessions` redirects anonymous users to login and non-peers to the dashboard.
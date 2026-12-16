# Coordinated primary schedule re-registration
Change only the evening ATR and evolution cron from equivalent UTC to explicit
Asia/Seoul. Morning UTC schedules and all existing window, calendar, receipt,
concurrency, permissions and data guards unchanged. Evolution exact event
comparisons updated. Preserve RRE upstream provenance. The transitional Neon
package accepts only the two exact reviewed versions of each changed workflow;
all other receiver pins unchanged. Legacy pins are needed so the tested package
can be activated BEFORE main is switched, without interrupting backup dispatch.
Remove them in a separate cleanup after live verification.

Prior ATR 01adaba1a03d6627e4edf25627d96f8c21fb8691
New ATR 6fad27ee0ba87d0f6efd386e7abd3f8a398662ef
Prior evolution 220ab9b803b015bc52afb2100c0cae25cb7597ed
New evolution d2b20e1e8e9ddd579120db1dcb8487c97e96b445

Deployment order: verify full CI, package hash and both exact old/new receivers;
confirm current independent audits/receipts and no active audit window; deploy
the transition package with existing secret/config names retained; read back
active deployment and both old pins; merge this exact PR with expected head;
read back new hashes; verify real schedule delivery and independent fallback.
Do not merge before the transitional Neon package is active. Do not edit or
disable existing clocks. No claim that GitHub's provider-side timing is fixed.
No January calendar expansion. No UI, trading, provider or database changes.

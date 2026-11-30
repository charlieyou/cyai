# Rented machines for workers

Use this when the user asks for a cloud machine that workers need, such as hardware the home machine does not have. Rented machines cost money by the hour and capacity can be scarce, so the coordinator runs them, not the workers.

## Rules

- Create exactly one machine, and only for the job the user asked for. Another machine needs a new user message. Write the request and its scope into the schedule prompt with the date.
- Only the coordinator creates, uses and deletes it. Tell workers: "I run the machine and send you the logs; do not create, use or delete one yourself." Treat a worker that touches a machine as breaking a rule.
- Use one machine name per effort, and check every provider's list on every check-in (for example `doctl compute droplet list` and `runpodctl pod list --all`). Look for any machine you created, not only ones with the current name.
- Delete the machine only after every log and output file is copied to the home machine and you have checked them there (files present, sizes non-zero, done markers present, the expected number of result lines). Then delete it at once and confirm that every provider's list is empty. Deleting while a job is running loses the job; this happened twice.
- Never leave a machine idle. On each check-in, if a machine exists and no job is running on it, finish the copy and delete it.
- Before the full job, check the machine with one short job (devices visible, one short run of the real command), because a provider's image may differ from what you tested.

## Waiting for capacity

Use the provider's tooling directly. Before creating a machine, confirm that every provider's list succeeded and no machine already exists for this job. Retry only after an explicit capacity refusal. If the outcome is unclear, reconcile it with the provider before attempting another create. If the agreed wait limit expires, report it and wait for the user before retrying.

## Running the job

Use an image with working SSH and `rsync`, or configure them before starting the job.

Build what the remote machine runs on the home machine from the exact commits involved, record checksums, and have the remote job print them so the logs prove what ran. When building several artifacts or jobs, upload and start the first ready job on the rented machine while remaining builds finish compiling locally so the machine does not sit idle. Exclude large local cache directories from `rsync`, and redirect stdin/stdout/stderr (`</dev/null >/path/log 2>&1 &`) when starting remote background jobs over SSH so the SSH command exits cleanly. Put the copied logs under the worker's worktree (for example `<worktree>/.amp/in/logs/<provider>-<id>/`) and send the worker their paths.

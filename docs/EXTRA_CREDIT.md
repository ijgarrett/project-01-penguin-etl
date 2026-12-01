# Extra credit: steps and evidence

The project allows up to 15 extra-credit points. This repository targets four items (20 possible, capped at 15):

| Item | Points | Status | Evidence |
|---|---|---|---|
| Run metrics: records read, rejected, written, elapsed time | +5 | Done | Log lines in [`results/docker-run.txt`](../results/docker-run.txt), [`expected_output/metrics.json`](../expected_output/metrics.json) |
| Load into a database (MySQL), credentials from env vars, `.env.example` | +5 | Done | [`results/compose-mysql-run.txt`](../results/compose-mysql-run.txt), [`results/mysql-query.txt`](../results/mysql-query.txt), [`results/metrics-with-mysql.json`](../results/metrics-with-mysql.json) |
| Image on GitHub Container Registry with a version tag | +5 | Done | [`results/ghcr-image.txt`](../results/ghcr-image.txt), [`results/ghcr-run.txt`](../results/ghcr-run.txt) |
| Cloud execution on EC2 | +5 | Steps below | `results/ec2-run.txt`, `results/ec2-output/`, `results/ec2-console.png` |

Run every command from the top directory of the repository unless a step says otherwise.

---

## 1. Run metrics (done)

Every run logs one metrics line plus per-stage timings, and writes `output/metrics.json`:

```text
INFO penguin_etl: Run metrics: read=344 valid=342 rejected=2 summary_rows_written=5 database_rows_written=skipped elapsed=0.021s
INFO penguin_etl: Stage timings: extract=0.003s, transform=0.014s, load=0.004s
```

`metrics.json` also counts rejected rows by reason (`rejection_reasons`) and records the start time in UTC. The test `test_pipeline_sample_produces_expected_output_files` checks the counts.

## 2. MySQL load (done)

The pipeline loads the summary into the MySQL table `species_island_summary` only when `DBHOST` is set. It reads `DBHOST`, `DBPORT`, `DBUSER`, `DBPASS`, and `DBNAME` from the environment, the same names as in Class 04. Every run replaces the table contents in one transaction, so reruns never duplicate rows. Reproduce it with the bundled MySQL container:

```bash
cp .env.example .env          # then change both passwords in .env
docker compose run --rm --build etl
docker compose exec db sh -c 'mysql -u"$MYSQL_USER" -p"$MYSQL_PASSWORD" "$MYSQL_DATABASE" -e "SELECT * FROM species_island_summary"'
docker compose down           # add -v to also delete the MySQL volume
```

To load into another MySQL server instead (for example the Class 04 RDS instance), set `DBHOST` and the other variables in `.env` to that server and run:

```bash
docker run --rm --env-file .env -v "$(pwd)/data:/app/data:ro" -v "$(pwd)/output:/app/output" penguin-etl:1.0.0
```

---

## 3. Publish the image to GitHub Container Registry (done)

Published as [`ghcr.io/ijgarrett/penguin-etl:1.0.0`](https://github.com/users/ijgarrett/packages/container/package/penguin-etl), public and linked to this repository. These are the steps used, for rebuilding a new version.

You need a GitHub **personal access token (classic)** with the `write:packages` scope, as in Lab 09, Step 5. If you still have the token from Class 09 or Lab 09, reuse it.

```bash
# 1. Log in. read -s hides the token and keeps it out of your shell history.
read -s CR_PAT
echo "$CR_PAT" | docker login ghcr.io -u ijgarrett --password-stdin

# 2. Build, tag with the version, and push.
docker build -t penguin-etl:1.0.0 .
docker tag penguin-etl:1.0.0 ghcr.io/ijgarrett/penguin-etl:1.0.0
docker push ghcr.io/ijgarrett/penguin-etl:1.0.0

# 3. Save what the registry now holds (name, digest, platform).
docker buildx imagetools inspect ghcr.io/ijgarrett/penguin-etl:1.0.0 | tee results/ghcr-image.txt
```

**Make the package public.** A grader can pull the image without logging in only if the package is public. Open `https://github.com/ijgarrett?tab=packages`, select **penguin-etl**, then **Package settings** → **Danger Zone** → **Change visibility** → **Public**. The `org.opencontainers.image.source` label in the `Dockerfile` already links the package to this repository. Be aware that GitHub does not let you make a public package private again. Lab 09 told you to keep its image private; for this project the documented `docker run ghcr.io/...` command needs the package to be public.

**Prove that it runs without a build**, the way a grader would: log out, delete both local copies, then run straight from the registry.

```bash
docker logout ghcr.io
docker rmi ghcr.io/ijgarrett/penguin-etl:1.0.0 penguin-etl:1.0.0
mkdir -p output
{ echo '$ docker run --rm -v "$(pwd)/data:/app/data:ro" -v "$(pwd)/output:/app/output" ghcr.io/ijgarrett/penguin-etl:1.0.0'
  docker run --rm -v "$(pwd)/data:/app/data:ro" -v "$(pwd)/output:/app/output" ghcr.io/ijgarrett/penguin-etl:1.0.0 2>&1
  echo "exit status: $?"; echo; cat output/summary.csv; } | tee results/ghcr-run.txt
```

**Save as evidence:**

- `results/ghcr-image.txt`: the image name `ghcr.io/ijgarrett/penguin-etl:1.0.0` with its digest
- `results/ghcr-run.txt`: the pipeline log and summary from the pulled image, while logged out

Rebuild the local image afterwards with `docker build -t penguin-etl:1.0.0 .` if you deleted it.

---

## 4. Run on an EC2 instance (you run this)

This follows Lab 07 (AWS Academy Learner Lab, `us-east-1`, key `vockey`, security group `launch-wizard-1`, Ubuntu on `t3.micro`). The instance only needs Docker and internet access; it uses no other AWS services, so it needs no instance profile. Push this repository to GitHub first (see the README), so the instance can clone it.

**On your computer:** start the Learner Lab, copy the fresh **AWS CLI** credentials into `~/.aws/credentials` (the old session token has expired), then:

```bash
aws sts get-caller-identity          # must print your account, not ExpiredToken

IID=$(aws ec2 run-instances \
  --image-id ami-0b6d9d3d33ba97d99 \
  --instance-type t3.micro \
  --key-name vockey \
  --security-groups launch-wizard-1 \
  --user-data file://scripts/ec2-bootstrap.sh \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=ds2022-penguin-etl}]' \
  --query 'Instances[0].InstanceId' --output text)
echo "$IID"

aws ec2 wait instance-running --instance-ids "$IID"
IP=$(aws ec2 describe-instances --instance-ids "$IID" \
  --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)
echo "$IP"

# Wait until the user-data script has installed Docker (a few minutes).
ssh -i ~/.ssh/labsuser.pem -o StrictHostKeyChecking=accept-new ubuntu@"$IP" 'cloud-init status --wait'
```

If `ami-0b6d9d3d33ba97d99` is no longer available, use the Ubuntu AMI from the current class instructions.

**On the instance** (`ssh -i ~/.ssh/labsuser.pem ubuntu@"$IP"`):

```bash
git clone https://github.com/ijgarrett/project-01-penguin-etl.git
cd project-01-penguin-etl
# Builds the image from the clone and runs it with the documented command.
# To use the published image instead (no build), add: ghcr.io/ijgarrett/penguin-etl:1.0.0
bash scripts/ec2-run-evidence.sh | tee ec2-run.txt
exit
```

Do not use `sudo` here: a root-owned `output/` folder is not writable for the container's user. The user-data script added `ubuntu` to the `docker` group, and that applies to every login after `cloud-init status --wait` returned. If `docker` still says `permission denied ... docker.sock`, log out and SSH in again.

**Back on your computer:** copy the evidence into the repository, then terminate the instance.

```bash
mkdir -p results/ec2-output
scp -i ~/.ssh/labsuser.pem ubuntu@"$IP":project-01-penguin-etl/ec2-run.txt results/ec2-run.txt
scp -i ~/.ssh/labsuser.pem "ubuntu@$IP:project-01-penguin-etl/output/*" results/ec2-output/

aws ec2 terminate-instances --instance-ids "$IID"
aws ec2 wait instance-terminated --instance-ids "$IID"
aws ec2 describe-instances --instance-ids "$IID" --query 'Reservations[0].Instances[0].State.Name'   # "terminated"
```

**Save as evidence:**

- `results/ec2-run.txt`: shows the EC2 instance ID, instance type and zone, the pipeline log, the output files listed after the container exited, and that `summary.csv` matches `expected_output/summary.csv`
- `results/ec2-output/summary.csv`, `rejected_records.csv`, `metrics.json`: the saved output copied from the instance
- `results/ec2-console.png` (recommended): a screenshot of the EC2 console showing the instance `ds2022-penguin-etl` while it is running

Then commit and push the new files in `results/`.

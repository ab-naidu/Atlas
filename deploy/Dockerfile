FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp
WORKDIR /opt/caliper
COPY --chmod=0444 deploy/requirements.lock ./deploy/requirements.lock
RUN python -m pip install --no-cache-dir --only-binary=:all: --require-hashes -r deploy/requirements.lock
# A private checkout may use umask 077. Only the allowlisted, non-secret code
# and fixtures are copied. Keep them readable for an arbitrary non-root UID.
COPY --chmod=0444 engineering_tools.py reconciliation.py present_worth.py ./
COPY --chmod=0444 deploy/verify.py deploy/advisor.py deploy/approval.py deploy/__main__.py deploy/demo_page.py deploy/history.py ./deploy/
COPY --chmod=0644 deploy/example/policy/checks.json ./deploy/example/policy/
COPY --chmod=0644 deploy/example/project/issued.csv deploy/example/project/survey.csv ./deploy/example/project/
# BuildKit can also apply file modes to newly created destination directories.
RUN chmod 0755 deploy deploy/example deploy/example/policy deploy/example/project
USER 10001:10001
ENTRYPOINT ["python", "-m", "deploy"]

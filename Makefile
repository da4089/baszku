# Baszku — local development and deployment.
#
#   make run                 dev server on http://127.0.0.1:8080 (auto-reloads)
#   make test                run the test suite
#   make lint                check lessons against the lexicon
#   make import XLSX="docs/Baszku Lexicon V1.4.xlsx"   import a new lexicon
#   make audio               generate missing pronunciation audio (needs espeak-ng)
#   make deploy              test, lint, rsync to the VPS and restart (refuses uncommitted changes)
#   make deploy-setup        one-time VPS setup (service user, directories, systemd units)
#   make logs                follow the service log on the VPS
#   make backup              download the newest nightly backup (NOW=1: take a fresh one first)
#   make backup-status       show the backup timer and the backups on the VPS
#
# Deploy settings live in config.mk (git-ignored); see config.mk.example.

HOST ?= 127.0.0.1
PORT ?= 8080

DEPLOY_HOST ?= vps.example.org
DEPLOY_USER ?= $(USER)
DEPLOY_DIR  ?= /site/baszku
SERVICE     ?= baszku
-include config.mk

SSH    := ssh $(DEPLOY_USER)@$(DEPLOY_HOST)
REMOTE_UV := PATH=$$HOME/.local/bin:$$PATH UV_PYTHON_INSTALL_DIR=$(DEPLOY_DIR)/.python uv
RSYNC_EXCLUDES := --exclude .git/ --exclude .venv/ --exclude .python/ --exclude data/ \
                  --exclude backups/ --exclude audio/ --exclude '__pycache__/' \
                  --exclude .pytest_cache/ --exclude config.mk --exclude docs/ --exclude REVISION

.PHONY: run test lint import audio check-clean deploy deploy-setup logs backup backup-status

run:
	uv run python -m server --debug --host $(HOST) --port $(PORT)

test:
	uv run pytest -q

lint:
	uv run python -m tools.lint_content

import:
	@test -n "$(XLSX)" || { echo 'usage: make import XLSX="docs/Baszku Lexicon V1.4.xlsx"'; exit 1; }
	uv run python -m tools.import_lexicon "$(XLSX)" $(ARGS)

audio:
	uv run python -m tools.make_audio $(ARGS)

check-clean:
	@if [ -n "$$(git status --porcelain)" ]; then \
	  echo "Refusing to deploy: uncommitted or untracked changes:"; \
	  git status --short; exit 1; \
	fi

deploy: check-clean test lint
	rsync -az --delete $(RSYNC_EXCLUDES) ./ $(DEPLOY_USER)@$(DEPLOY_HOST):$(DEPLOY_DIR)/
	$(SSH) 'cd $(DEPLOY_DIR) && echo "$(shell git rev-parse --short HEAD)" > REVISION \
	  && $(REMOTE_UV) sync --frozen --no-dev --python-preference only-managed \
	  && $(REMOTE_UV) run --no-sync python -m tools.make_audio \
	  && sudo systemctl restart $(SERVICE) && sleep 2 && systemctl is-active $(SERVICE)'
	@echo "Deployed $$(git rev-parse --short HEAD) to $(DEPLOY_HOST):$(DEPLOY_DIR)"

deploy-setup:
	$(SSH) 'id baszku >/dev/null 2>&1 || sudo useradd --system --no-create-home --shell /usr/sbin/nologin baszku'
	$(SSH) 'sudo mkdir -p $(DEPLOY_DIR) && sudo chown $(DEPLOY_USER): $(DEPLOY_DIR) && chmod 755 $(DEPLOY_DIR)'
	scp deploy/baszku.service deploy/baszku-backup.service deploy/baszku-backup.timer $(DEPLOY_USER)@$(DEPLOY_HOST):/tmp/
	$(SSH) -t 'sudo mv /tmp/baszku.service /tmp/baszku-backup.service /tmp/baszku-backup.timer /etc/systemd/system/ \
	  && sudo chown root: /etc/systemd/system/baszku*.service /etc/systemd/system/baszku-backup.timer \
	  && sudo systemctl daemon-reload \
	  && sudo systemctl enable $(SERVICE) baszku-backup.timer \
	  && sudo systemctl start baszku-backup.timer'
	@echo
	@echo "Next:"
	@echo "  1. On the VPS, install uv for $(DEPLOY_USER) if needed: curl -LsSf https://astral.sh/uv/install.sh | sh"
	@echo "     and, for audio: sudo apt install espeak-ng ffmpeg"
	@echo "  2. Add the locations in deploy/nginx-baszku.conf to your nginx site and reload nginx."
	@echo "  3. make deploy"
	@echo "  4. Visit the site and create the first account: it becomes the admin."

logs:
	$(SSH) 'sudo journalctl -u $(SERVICE) -f'

backup:
	@mkdir -p backups
	@if [ "$(NOW)" = "1" ]; then $(SSH) 'sudo systemctl start baszku-backup.service'; fi
	@latest=$$($(SSH) 'sudo ls -1t /var/lib/baszku/backups/ | head -1'); \
	  test -n "$$latest" || { echo "No backups on the server yet (try NOW=1)."; exit 1; }; \
	  $(SSH) "sudo cat /var/lib/baszku/backups/$$latest" > "backups/$$latest"; \
	  echo "Saved backups/$$latest"

backup-status:
	$(SSH) 'systemctl list-timers baszku-backup.timer --no-pager; sudo ls -lh /var/lib/baszku/backups/'

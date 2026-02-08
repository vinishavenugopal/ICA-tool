# Dockerfile : How to build the Docker image for running the application

FROM python:3.11-slim 

# ---------- Environment ----------
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# ---------- Dependencies ----------
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends \
        bash git curl unzip wget ca-certificates default-jre-headless \
        build-essential cmake swig zlib1g-dev; \
    rm -rf /var/lib/apt/lists/*


# ---------- Python Requirements ----------
#COPY requirements.txt .
#RUN python -m pip install -r requirements.txt

# ---------- Python Packages ----------
RUN python -m pip install -U pip && \
    python -m pip install --timeout 120 --retries 10 numpy && \
    python -m pip install --timeout 120 --retries 10 \
        watchdog pyyaml pandas jinja2 openpyxl interop

# ---------- Install ICA v2 CLI (Linux) ----------
ARG ICAV2_VERSION=2.36.0
RUN set -eux; \
    tmpdir="$(mktemp -d)"; cd "$tmpdir"; \
    curl -fsSL "https://stratus-documentation-us-east-1-public.s3.amazonaws.com/cli/${ICAV2_VERSION}/ica-linux-amd64.zip" -o icav2.zip; \
    unzip -q icav2.zip; \
    install -m 0755 linux-amd64/icav2 /usr/local/bin/icav2; \
    cd /; rm -rf "$tmpdir"

# ----------- Install nvm and Node.js -----------
# test with: docker compose build --no-cache multiqc_runner; 
# test with : docker compose run --rm multiqc_runner sh -lc 'command -v node && node -v && npm -v'

SHELL ["/bin/bash", "-lc"]

ENV NVM_DIR=/usr/local/nvm
ENV NVM_VERSION=v0.40.3

RUN set -eo pipefail \
 && mkdir -p "$NVM_DIR" \
 && curl -fsSL "https://raw.githubusercontent.com/nvm-sh/nvm/${NVM_VERSION}/install.sh" | bash -s -- --no-use \
 \
 # nvm.sh isn't nounset-clean; disable -u while loading/using it
 && set +u \
 && source "$NVM_DIR/nvm.sh" \
 && nvm install 22 \
 && nvm alias default 22 \
 \
 # re-enable -u for the rest
 && set -u \
 \
 # Create stable symlinks into /usr/local/bin so node is on PATH for all processes
 && node_bin_dir="$NVM_DIR/versions/node/$(bash -lc 'source "'"$NVM_DIR"'/nvm.sh"; nvm version')/bin" \
 && ln -sf "$node_bin_dir/node" /usr/local/bin/node \
 && ln -sf "$node_bin_dir/npm"  /usr/local/bin/npm \
 && ln -sf "$node_bin_dir/npx"  /usr/local/bin/npx \
 \
 # sanity checks
 && command -v node \
 && node -v && npm -v

RUN echo 'export NVM_DIR=/usr/local/nvm' >> /etc/bash.bashrc \
 && echo '[ -s "$NVM_DIR/nvm.sh" ] && source "$NVM_DIR/nvm.sh"' >> /etc/bash.bashrc





# ---------- App ----------
#WORKDIR /app
#COPY . /app

WORKDIR /app/run
COPY run/ /app/run/

CMD ["python", "run.py"]
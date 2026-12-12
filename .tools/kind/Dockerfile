FROM docker:27.5.1-cli
ARG KIND_VERSION=v0.33.0
RUN wget -q -O /usr/local/bin/kind "https://github.com/kubernetes-sigs/kind/releases/download/${KIND_VERSION}/kind-linux-amd64" \
 && wget -q -O /tmp/kind.sha256 "https://github.com/kubernetes-sigs/kind/releases/download/${KIND_VERSION}/kind-linux-amd64.sha256sum" \
 && cat /tmp/kind.sha256 \
 && echo "$(cut -d' ' -f1 /tmp/kind.sha256)  /usr/local/bin/kind" | sha256sum -c - \
 && chmod +x /usr/local/bin/kind
ENTRYPOINT ["kind"]

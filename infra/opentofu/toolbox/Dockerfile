FROM docker:27.5.1-cli@sha256:851f91d241214e7c6db86513b270d58776379aacc5eb9c4a87e5b47115e3065c
ARG TOFU_VERSION
# The docker CLI is required: the kind provider drives the daemon through it.
RUN test -n "$TOFU_VERSION" \
 && apk add --no-cache ca-certificates \
 && case "$(uname -m)" in x86_64) arch=amd64;; aarch64) arch=arm64;; *) echo "Unsupported architecture" >&2; exit 1;; esac \
 && base="https://github.com/opentofu/opentofu/releases/download/v${TOFU_VERSION}" \
 && name="tofu_${TOFU_VERSION}_linux_${arch}.zip" \
 && cd /tmp \
 && wget -q "$base/$name" \
 && wget -q "$base/tofu_${TOFU_VERSION}_SHA256SUMS" \
 && grep " $name\$" "tofu_${TOFU_VERSION}_SHA256SUMS" | sha256sum -c - \
 && unzip -q "$name" tofu -d /usr/local/bin \
 && chmod 0755 /usr/local/bin/tofu \
 && rm -f /tmp/tofu_* \
 && tofu version
ENV TF_IN_AUTOMATION=1

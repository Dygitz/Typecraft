FROM ubuntu:24.04
COPY *.deb /tmp/typecraft.deb
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      /tmp/typecraft.deb dbus-x11 xvfb xauth fonts-dejavu-core ca-certificates zlib1g \
    && rm -f /tmp/typecraft.deb && rm -rf /var/lib/apt/lists/* \
    && ! command -v python3 && ! command -v python
USER ubuntu
WORKDIR /home/ubuntu
ENV WEBKIT_DISABLE_COMPOSITING_MODE=1
CMD ["dbus-run-session", "--", "xvfb-run", "-a", "typecraft", "--smoke-test"]

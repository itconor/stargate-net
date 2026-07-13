ARG BUILD_FROM
FROM $BUILD_FROM

# ffmpeg for the rendered takeover video; symbol fonts so glyphs/message render
RUN apk add --no-cache ffmpeg ttf-dejavu font-noto font-noto-extra curl \
    && pip3 install --no-cache-dir aiohttp catt pillow

COPY rootfs /
RUN chmod +x /run.sh

# Sound effects are fan-use assets — not redistributed in this repo. Fetch any
# that are missing at build time from their original public sources
# (RafaelDeJongh/cap_resources and adcox/stargate-dialing-computer).
RUN set -e; SND=/app/web/sounds; mkdir -p "$SND"; \
    CAP=https://raw.githubusercontent.com/RafaelDeJongh/cap_resources/master/sound; \
    ADX=https://raw.githubusercontent.com/adcox/stargate-dialing-computer/master/aud; \
    for f in chevron gate_open gate_travel gate_close dial_fail; do \
        [ -s "$SND/$f.mp3" ] || curl -fsSL -o "$SND/$f.mp3" "$CAP/$f.mp3"; done; \
    [ -s "$SND/unscheduled.mp3" ] || curl -fsSL -o "$SND/unscheduled.mp3" "$ADX/unscheduled_offworld_activation.mp3"; \
    [ -s "$SND/chevron_in.mp3" ]  || curl -fsSL -o "$SND/chevron_in.mp3"  "$ADX/chevron_incoming_1.mp3"

CMD ["/run.sh"]

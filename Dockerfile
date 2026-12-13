# The Braveheart Lichess bot image. JAWS builds this file for linux/amd64, runs
# the check named in the label below and publishes that digest.

# --- the reviewed engine release, checked against .jaws/weights.json ---------
FROM python:3.12-slim AS engine
COPY .jaws/acceptance.py .jaws/build.py .jaws/runtime.py .jaws/weights.json /src/
RUN python /src/build.py /tmp/downloads /opt/engine

# --- lichess-bot at the commit run.sh pins (it publishes no release tags) ----
FROM python:3.12-slim AS fetch
ARG LICHESS_BOT_COMMIT=afa430da25cb6d506c878d3ca2fa155be8da625d
ADD https://github.com/lichess-bot-devs/lichess-bot.git#${LICHESS_BOT_COMMIT} /opt/lichess-bot
RUN rm -rf /opt/lichess-bot/.github /opt/lichess-bot/test_bot /opt/lichess-bot/docs

# --- runtime ------------------------------------------------------------------
FROM python:3.12-slim
LABEL org.opencontainers.image.description="lichess-bot running a reviewed Braveheart release"
# JAWS runs this command in the image, offline, and reads its exit code.
LABEL io.github.jaws-platform.check.v1='["python","/opt/beacon_bot.py","smoke"]'
# uid/gid 1000: the instance owns the mounted records directory as 1000.
RUN groupadd --gid 1000 bot && useradd --uid 1000 --gid 1000 --create-home --shell /usr/sbin/nologin bot
COPY --from=fetch /opt/lichess-bot /opt/lichess-bot
RUN pip install --no-cache-dir --disable-pip-version-check -r /opt/lichess-bot/requirements.txt
COPY --from=engine /opt/engine/ /opt/engine/
COPY config.yml /opt/lichess-bot/config.template.yml
COPY --chmod=0444 .jaws/image/entrypoint.py .jaws/runtime.py /opt/
COPY --chmod=0444 .jaws/bot.py /opt/beacon_bot.py
COPY --chmod=0444 .jaws/weights.json /opt/braveheart-weights.json
RUN install -d -o bot -g bot /opt/lichess-bot/game_records \
    && chown -R bot:bot /opt/lichess-bot
ENV ENGINE_BINARY=braveheart \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
USER bot
WORKDIR /opt/lichess-bot
# lichess-bot handles SIGINT itself: the first one lets the game in progress
# finish (quit_after_all_games_finish), so the reconciler sends exactly one.
STOPSIGNAL SIGINT
ENTRYPOINT ["python", "/opt/beacon_bot.py"]

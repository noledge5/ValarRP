# ValarRP in the browser (step 3, decisions 2, 175 and 188). Data lie outside the image in /daten.
# CI builds the image after every merge and puts it at ghcr.io/noledge5/valarrp; the Synology fetches it there.
FROM python:3.13-slim
LABEL org.opencontainers.image.source=https://github.com/noledge5/ValarRP

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# decision 301: the engine room keeps the author's own data files in /daten/werkstatt/data; the setting reads them
ENV VALAR_DATEN=/daten
# Version for the settings (decision 211): CI sets commit and build time; without them it says “development”.
ARG VALAR_VERSION=""
ARG VALAR_BUILT=""
ENV VALAR_VERSION=$VALAR_VERSION VALAR_BUILT=$VALAR_BUILT
RUN pip install --no-cache-dir "pydantic>=2.7,<3" "pyyaml>=6,<7" "wsgidav>=4.3,<5"

WORKDIR /app
COPY valar/ valar/
COPY welt/ welt/
RUN useradd --system --uid 1000 --no-create-home valar && mkdir /daten && chown valar /daten
USER valar

VOLUME /daten
EXPOSE 8000
HEALTHCHECK --interval=1m --timeout=5s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/stil.css', timeout=3)"]
CMD ["python", "-m", "valar.web", "--daten", "/daten", "--adresse", "0.0.0.0", "--port", "8000"]

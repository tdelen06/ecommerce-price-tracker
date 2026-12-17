FROM python:3.13-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m tracker && mkdir data && chown tracker data
COPY app.py sources.py pipeline.py schema.sql ./
COPY static ./static
USER tracker
EXPOSE 8765
CMD ["uvicorn","app:app","--host","0.0.0.0","--port","8765"]

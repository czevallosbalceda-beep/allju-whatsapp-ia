FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
ENV ALLJU_DB=/data/allju_bot.sqlite3
VOLUME /data
CMD ["uvicorn", "app.servidor:app", "--host", "0.0.0.0", "--port", "8000"]

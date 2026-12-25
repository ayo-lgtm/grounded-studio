FROM public.ecr.aws/docker/library/python:3.12-alpine3.23 AS runtime
RUN apk upgrade --no-cache && apk add --no-cache ffmpeg font-dejavu ca-certificates libstdc++ libcurl \
    && ffmpeg -hide_banner -filters | grep -w subtitles \
    && ffmpeg -hide_banner -encoders | grep -w libx264
RUN pip install --no-cache-dir boto3==1.38.46
WORKDIR /var/task
COPY grounded ./grounded
COPY handler.py .
ENV PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["python","handler.py"]

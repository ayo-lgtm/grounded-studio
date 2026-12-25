FROM public.ecr.aws/docker/library/python:3.12-slim-trixie
WORKDIR /var/task
RUN apt-get update && apt-get -y upgrade && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core ca-certificates && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir awslambdaric==3.1.1 boto3==1.38.46
COPY grounded ./grounded
COPY handler.py .
ENV PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["python","-m","awslambdaric"]
CMD ["handler.main"]

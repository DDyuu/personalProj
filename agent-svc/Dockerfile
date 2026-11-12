FROM docker.m.daocloud.io/library/python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml ./
COPY app ./app
COPY skills ./skills
# 按 pyproject 安装全部运行依赖（aio-pika / langgraph / numpy 等），
# 只装部分依赖会导致消费者与归因子图在容器内 import 失败。
RUN pip install --no-cache-dir \
        -i https://pypi.tuna.tsinghua.edu.cn/simple \
        --timeout 120 --retries 5 . \
    && python -c "import aio_pika, langgraph"

RUN useradd --create-home --shell /usr/sbin/nologin agent
USER agent

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

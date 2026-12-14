"""Publish committed jobs and consume durable RabbitMQ messages."""
import logging
import os
from time import sleep, time

import pika
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from seccrm.database import build_database
from seccrm.models import Alert, AlertJob, AuditEvent, Customer
from seccrm.processing import evaluate

QUEUE = "seccrm.alerts.v1"


def publish(factory, channel):
    # Recover unprocessed jobs even if the broker lost its volume.
    now = int(time())
    with factory.begin() as db:
        jobs = db.scalars(select(AlertJob).where(AlertJob.retry_at <= now)
                          .order_by(AlertJob.retry_at, AlertJob.alert_id)
                          .limit(25).with_for_update(skip_locked=True))
        for job in jobs:
            channel.basic_publish(exchange="", routing_key=QUEUE, mandatory=True,
                                  body=str(job.alert_id).encode(),
                                  properties=pika.BasicProperties(delivery_mode=2))
            job.retry_at = now + 300


def process(factory, alert_id):
    with factory.begin() as db:
        job = db.get(AlertJob, alert_id, with_for_update=True)
        if job is None:
            return
        alert = db.get(Alert, alert_id)
        evaluate(db, alert)
        customer = db.get(Customer, alert.customer_id)
        db.add(AuditEvent(organization=customer.organization, actor="worker",
                          action="alert.scored", target_id=alert.id))
        db.delete(job)


def run(factory):
    params = pika.URLParameters(os.environ["AMQP_URL"])
    params.blocked_connection_timeout = 20
    connection = pika.BlockingConnection(params)
    try:
        channel = connection.channel()
        channel.queue_declare(queue=QUEUE, durable=True)
        channel.confirm_delivery()
        while True:
            publish(factory, channel)
            for _ in range(25):
                method, _, body = channel.basic_get(queue=QUEUE, auto_ack=False)
                if method is None:
                    connection.sleep(1)
                    break
                if not body.isdigit() or len(body) > 10 or int(body) > 2147483647:
                    channel.basic_reject(method.delivery_tag, requeue=False)
                    continue
                process(factory, int(body))
                channel.basic_ack(method.delivery_tag)
    finally:
        if connection.is_open:
            connection.close()


if __name__ == "__main__":
    _, sessions = build_database()
    while True:
        try:
            run(sessions)
        except (pika.exceptions.AMQPError, SQLAlchemyError, OSError) as exc:
            logging.warning("Worker retrying after %s", type(exc).__name__)
            sleep(5)

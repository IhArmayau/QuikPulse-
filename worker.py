import os
import redis
from rq import Worker, Queue
from dotenv import load_dotenv

load_dotenv()

# Connect to the Redis 'Waiting Room'
listen = ['quikflo-tasks']
redis_url = os.environ.get('REDIS_URL', 'redis://localhost:6379')
conn = redis.from_url(redis_url)

if __name__ == '__main__':
    # We pass the connection directly to the Queues
    queues = [Queue(name, connection=conn) for name in listen]
    
    worker = Worker(queues, connection=conn)
    
    print("🚀 QuikFlo Worker is starting...")
    print(f"📡 Listening on queue: {listen}")
    print("⏳ Waiting for invoices and heavy tasks...")
    
    worker.work()

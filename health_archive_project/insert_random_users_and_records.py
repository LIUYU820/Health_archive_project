import random
from datetime import datetime, timedelta
import pymysql

conn = pymysql.connect(
    host='localhost',
    user='root',
    password='000000',
    database='health_system',
    charset='utf8mb4'
)
cursor = conn.cursor()

start_date = datetime(2025, 1, 1)
end_date = datetime(2025, 7, 14)

def random_date(start, end):
    delta = end - start
    random_days = random.randint(0, delta.days)
    random_seconds = random.randint(0, 86399)
    return start + timedelta(days=random_days, seconds=random_seconds)

# ✅ 生成100个不重复username
usernames = set()
while len(usernames) < 100:
    usernames.add(f"user_{random.randint(100000, 999999)}")

user_sql = """
INSERT INTO users (username, password, phone, email, role, avatar, points, create_time)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
"""

user_records = []
for username in usernames:
    password = "pbkdf2:sha256:260000$测试密码"
    phone = "1" + ''.join(random.choices("3456789", k=1)) + ''.join(random.choices("0123456789", k=9))
    email = f"{username}@example.com"
    role = 'user'
    avatar = ''
    points = 0
    create_time = random_date(start_date, end_date).strftime('%Y-%m-%d %H:%M:%S')
    user_records.append((username, password, phone, email, role, avatar, points, create_time))

cursor.executemany(user_sql, user_records)
conn.commit()
print(f"✅ 成功插入 {len(user_records)} 个不重复用户")

cursor.execute("SELECT id FROM users ORDER BY id DESC LIMIT 100")
user_ids = [row[0] for row in cursor.fetchall()]

health_sql = """
INSERT INTO health_records (user_id, height, weight, blood_pressure, blood_sugar, allergy, disease_history, note, record_date)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
"""

health_records = []
disease_samples = ['无', '高血压', '糖尿病', '冠心病', '高血脂']
allergy_samples = ['无', '青霉素', '花生', '海鲜', '尘螨']
today = datetime.today()

for user_id in user_ids:
    for _ in range(random.randint(5, 10)):
        height = random.randint(155, 185)
        weight = random.randint(50, 90)
        systolic = random.randint(110, 160)
        diastolic = random.randint(70, 100)
        blood_pressure = f"{systolic}/{diastolic}"
        blood_sugar = str(round(random.uniform(4.5, 8.5), 1))
        allergy = random.choice(allergy_samples)
        disease = random.choice(disease_samples)
        note = "随机生成档案"
        record_date = random_date(start_date, end_date).strftime('%Y-%m-%d %H:%M:%S')
        health_records.append((
            user_id, height, weight, blood_pressure, blood_sugar,
            allergy, disease, note, record_date
        ))

cursor.executemany(health_sql, health_records)
conn.commit()
print(f"✅ 为 {len(user_ids)} 个用户生成 {len(health_records)} 条健康档案")

cursor.close()
conn.close()

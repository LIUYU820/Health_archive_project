from flask import Flask, render_template, request, redirect, session, flash, url_for, jsonify
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
import mysql.connector
import os
from werkzeug.utils import secure_filename
from datetime import datetime, timedelta
import random
import string

os.makedirs('static/uploads', exist_ok=True)
UPLOAD_FOLDER = 'static/uploads'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.secret_key = 'your_secret_key'

# 数据库配置
db_config = {
    'host': 'localhost',
    'user': 'root',
    'password': '2005lyLY?',
    'database': 'test',
    'consume_results': True
}

PAYMENT_CONFIG = {
    'alipay': {
        'app_id': 'your_alipay_app_id',
        'notify_url': '/payment/callback/alipay',
        'return_url': '/my_appointments'
    },
    'wechatpay': {
        'appid': 'your_wechat_appid',
        'mch_id': 'your_wechat_mch_id',
        'notify_url': '/payment/callback/wechatpay'
    }
}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def generate_order_no():
    return datetime.now().strftime("%Y%m%d%H%M%S") + ''.join(random.choices(string.digits, k=4))

def check_schedule_conflict(doctor_id, start_time, end_time):
    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
                   SELECT *
                   FROM doctor_schedules
                   WHERE doctor_id = %s
                     AND (
                       (start_time <= %s AND end_time >= %s) OR
                       (start_time <= %s AND end_time >= %s) OR
                       (start_time >= %s AND end_time <= %s)
                       )
                   """, (doctor_id, start_time, start_time, end_time, end_time, start_time, end_time))
    conflict = cursor.fetchone()
    conn.close()
    return conflict is not None

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get('role') != 'admin':
            flash("只有管理员才能访问该页面", "warning")
            return redirect(url_for('doctors'))
        return f(*args, **kwargs)
    return decorated_function

def doctor_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get('role') != 'doctor':
            flash("医生权限 required", "warning")
            return redirect(url_for('home'))
        return f(*args, **kwargs)
    return decorated_function

# def add_points(user_id, amount, reason):
#     conn = None
#     try:
#         conn = mysql.connector.connect(**db_config)
#         cursor = conn.cursor()

#         # 确保用户积分记录存在
#         cursor.execute("""
#             INSERT INTO user_points (user_id, points) 
#             VALUES (%s, %s)
#             ON DUPLICATE KEY UPDATE points = points + VALUES(points)
#         """, (user_id, amount))

#         # 记录积分交易
#         cursor.execute("""
#             INSERT INTO point_transactions (user_id, points, reason)
#             VALUES (%s, %s, %s)
#         """, (user_id, amount, reason))

#         conn.commit()
#     except Exception as e:
#         if conn:
#             conn.rollback()
#         print(f"添加积分失败: {str(e)}")
#         raise
#     finally:
#         if conn:
#             conn.close()

@app.route('/')
def index():
    return render_template('index.html')


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        phone = request.form['phone']
        email = request.form['email']
        hashed_pw = generate_password_hash(password)

        try:
            conn = mysql.connector.connect(**db_config)
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO users (username, password, phone, email) 
                VALUES (%s, %s, %s, %s)
            """, (username, hashed_pw, phone, email))
            conn.commit()
            flash("注册成功，请登录！")
            return redirect('/login')
        except mysql.connector.errors.IntegrityError as e:
            if 'username' in str(e):
                flash("用户名已存在，请更换")
            elif 'phone' in str(e):
                flash("手机号已注册，请更换")
            elif 'email' in str(e):
                flash("邮箱已注册，请更换")
        except mysql.connector.Error as e:
            flash(f"数据库连接失败: {e}")
        finally:
            if conn:
                conn.close()
    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        login_id = request.form['login_id']
        password = request.form['password']

        conn = mysql.connector.connect(**db_config)
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT * FROM users 
            WHERE username = %s OR phone = %s OR email = %s
        """, (login_id, login_id, login_id))
        user = cursor.fetchone()
        conn.close()

        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            return redirect('/main')
        else:
            flash("用户名/手机号/邮箱或密码错误")

    return render_template('login.html')


@app.route('/main')
def main():
    return render_template('main.html')


@app.route('/logout')
def logout():
    session.clear()
    flash("已成功退出登录！")
    return redirect('/login')

@app.route('/health_records')
def health_records():
    if 'user_id' not in session:
        return redirect('/login')

    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT * FROM health_records WHERE user_id = %s ORDER BY record_date DESC", (session['user_id'],))
    records = cursor.fetchall()

    cursor.execute("SELECT COUNT(*) AS count FROM health_warnings WHERE user_id = %s AND status = 0", (session['user_id'],))
    alert_count = cursor.fetchone()['count']

    conn.close()
    return render_template('health_records.html', records=records, alert_count=alert_count)

@app.route('/submit_record', methods=['POST'])
def submit_record():
    if 'user_id' not in session:
        return redirect('/login')

    # 获取字段（不立即转换为 float）
    height = request.form.get('height', '').strip()
    weight = request.form.get('weight', '').strip()
    bp = request.form.get('blood_pressure', '').strip()
    bs = request.form.get('blood_sugar', '').strip()
    allergy = request.form.get('allergy', '').strip()
    history = request.form.get('disease_history', '').strip()
    note = request.form.get('note', '').strip()

    # 检查是否有必填字段为空
    if not all([height, weight, bp, bs]):
        flash("请将身高、体重、血压、血糖等信息填写完整后提交！")
        return redirect('/health_records')

    try:
        height = float(height)
        weight = float(weight)
        bs_val = float(bs)
    except ValueError:
        flash("身高、体重或血糖格式不正确，请输入数字！")
        return redirect('/health_records')

    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)

    # 插入健康档案
    cursor.execute("""
        INSERT INTO health_records 
        (user_id, height, weight, blood_pressure, blood_sugar, allergy, disease_history, note) 
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    """, (session['user_id'], height, weight, bp, bs, allergy, history, note))

    # 积分+5
    cursor.execute("UPDATE users SET points = points + 5 WHERE id = %s", (session['user_id'],))
    conn.commit()

    record_id = cursor.lastrowid

    # 计算 BMI
    height_m = height / 100
    bmi = round(weight / (height_m ** 2), 2)
    bmi_status = "偏瘦" if bmi < 18.5 else "正常" if bmi < 24 else "超重" if bmi < 28 else "肥胖"

    # 判断血压
    try:
        sys_bp, dia_bp = map(int, bp.split('/'))
        if sys_bp >= 140 or dia_bp >= 90:
            bp_status = "高血压"
        elif sys_bp < 90 or dia_bp < 60:
            bp_status = "低血压"
        else:
            bp_status = "正常"
    except:
        bp_status = "数据格式错误"

    # 判断血糖
    if bs_val < 3.9:
        bs_status = "低血糖"
    elif bs_val <= 6.1:
        bs_status = "正常"
    else:
        bs_status = "高血糖"

    suggestion = f"BMI：{bmi_status}，血压：{bp_status}，血糖：{bs_status}。请注意饮食、锻炼、定期检查。"

    # 插入报告
    cursor.execute("""
        INSERT INTO health_reports 
        (user_id, record_id, bmi, bmi_status, blood_pressure_status, blood_sugar_status, suggestion, report_date) 
        VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
    """, (session['user_id'], record_id, bmi, bmi_status, bp_status, bs_status, suggestion))
    conn.commit()
    conn.close()

    flash("健康档案和报告已成功保存！")
    return redirect('/health_records')


@app.route('/health_report')
def health_report():
    if 'user_id' not in session:
        return redirect('/login')

    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)

    # 🚫 不再查 h.record_date，因为 health_records 表中根本没有
    cursor.execute("""
        SELECT * FROM health_reports
        WHERE user_id = %s 
        ORDER BY report_date DESC
    """, (session['user_id'],))
    reports = cursor.fetchall()
    conn.close()

    if not reports:
        flash("还没有健康报告，请先填写健康档案")
        return redirect('/health_records')

    return render_template('health_report.html', reports=reports)


@app.route('/health_warnings')
def health_warning():
    if 'user_id' not in session:
        return redirect('/login')
    conn = mysql.connector.connect(**db_config)
    # 第一个 cursor：查最新健康记录
    cur1 = conn.cursor(dictionary=True)
    cur1.execute("SELECT * FROM health_records WHERE user_id = %s ORDER BY record_date DESC LIMIT 1",
                 (session['user_id'],))
    record = cur1.fetchone()
    cur1.close()
    if not record:
        conn.close()
        flash("请先填写健康档案")
        return redirect('/health_records')
    # 第二个 cursor：查是否已有预警
    cur2 = conn.cursor(dictionary=True)
    cur2.execute("SELECT * FROM health_warnings WHERE record_id = %s", (record['id'],))
    existing = cur2.fetchone()
    cur2.close()
    # 第三个 cursor：如无预警则生成
    if not existing:
        warnings = []
        try:
            sys_bp, dia_bp = map(int, record['blood_pressure'].split('/'))
            if sys_bp >= 140 or dia_bp >= 90:
                warnings.append(("高血压", f"血压偏高：{sys_bp}/{dia_bp} mmHg"))
            elif sys_bp < 90 or dia_bp < 60:
                warnings.append(("低血压", f"血压偏低：{sys_bp}/{dia_bp} mmHg"))
        except:
            warnings.append(("血压异常", "血压数据格式错误"))
        try:
            bs = float(record['blood_sugar'])
            if bs < 3.9:
                warnings.append(("低血糖", f"血糖偏低：{bs} mmol/L"))
            elif bs > 6.1:
                warnings.append(("高血糖", f"血糖偏高：{bs} mmol/L"))
        except:
            warnings.append(("血糖异常", "血糖数据格式错误"))
        cur3 = conn.cursor()
        for w_type, message in warnings:
            cur3.execute("""
                INSERT INTO health_warnings (user_id, record_id, warning_type, warning_message)
                VALUES (%s, %s, %s, %s)
            """, (session['user_id'], record['id'], w_type, message))
        conn.commit()
        cur3.close()
    # 第四个 cursor：查所有预警
    cur4 = conn.cursor(dictionary=True)
    cur4.execute("""
        SELECT w.*, h.record_date 
        FROM health_warnings w
        JOIN health_records h ON w.record_id = h.id
        WHERE w.user_id = %s ORDER BY warning_date DESC
    """, (session['user_id'],))
    warnings = cur4.fetchall()
    cur4.close()
    conn.close()
    return render_template('health_warnings.html', warnings=warnings)


@app.route('/health_trend_data')
def health_trend_data():
    if 'user_id' not in session:
        return jsonify({'error': '未登录'}), 401
    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True, buffered=True)
    cursor.execute("""
        SELECT record_date, height, weight, blood_pressure, blood_sugar
        FROM health_records WHERE user_id = %s ORDER BY record_date ASC
    """, (session['user_id'],))
    records = cursor.fetchall()
    conn.close()

    dates, heights, weights, sys_bps, dia_bps, blood_sugars = [], [], [], [], [], []
    for r in records:
        dates.append(r['record_date'].strftime('%Y-%m-%d'))
        heights.append(r['height'])
        weights.append(r['weight'])
        try:
            sys_bp, dia_bp = map(int, r['blood_pressure'].split('/'))
        except:
            sys_bp, dia_bp = None, None
        sys_bps.append(sys_bp)
        dia_bps.append(dia_bp)
        try:
            blood_sugars.append(float(r['blood_sugar']))
        except:
            blood_sugars.append(None)
    # 返回数据中添加heights字段
    return jsonify({
        'dates': dates,
        'heights': heights,  # 新增身高数据
        'weights': weights,
        'sys_bps': sys_bps,
        'dia_bps': dia_bps,
        'blood_sugars': blood_sugars
    })

@app.route('/doctors', methods=['GET', 'POST'])
def doctors():
    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)

    if request.method == 'POST':
        name = request.form['name']
        gender = request.form['gender']
        title = request.form['title']
        department = request.form['department']
        hospital = request.form['hospital']
        specialty = request.form['expertise']
        contact = request.form['contact']
        note = request.form['note']

        # 新增：获取医生用户名（假设表单中有此字段）
        username = request.form['username']

        # 新增：查找或创建用户，并设置角色为 doctor
        try:
            # 检查用户是否已存在
            cursor.execute("SELECT id FROM users WHERE username = %s", (username,))
            user_data = cursor.fetchone()

            if user_data:
                user_id = user_data['id']
                # 更新现有用户角色为 doctor
                cursor.execute("UPDATE users SET role = 'doctor' WHERE id = %s", (user_id,))
            else:
                # 创建新用户并设置角色为 doctor
                cursor.execute("""
                    INSERT INTO users (username, role, password)
                    VALUES (%s, 'doctor', %s)
                """, (username, generate_password_hash('TempPassword123')))  # 生成临时密码
                user_id = cursor.lastrowid  # 获取新插入的用户ID

            # 插入医生信息，使用正确的 user_id
            cursor.execute("""
                INSERT INTO doctors (user_id, name, gender, title, department, hospital, specialty, contact, note)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (user_id, name, gender, title, department, hospital, specialty, contact, note))

            conn.commit()
            flash("专家信息提交成功！")
        except Exception as e:
            conn.rollback()
            flash(f"提交失败: {str(e)}", "error")
        finally:
            conn.close()

        return redirect('/doctors')

    cursor.execute("SELECT * FROM doctors")
    doctors = cursor.fetchall()
    conn.close()

    return render_template('doctors.html', doctors=doctors, is_admin=session.get('role') == 'admin')

@app.route('/consult', methods=['GET', 'POST'])
def consult():
    if 'user_id' not in session:
        return redirect('/login')

    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)

    if request.method == 'POST':
        doctor_id = int(request.form['doctor_id'])
        question = request.form['question']
        cursor.execute("""
            INSERT INTO consultations (user_id, doctor_id, question) 
            VALUES (%s, %s, %s)
        """, (session['user_id'], doctor_id, question))
        cursor.execute("UPDATE users SET points = points + 10 WHERE id = %s", (session['user_id'],))
        conn.commit()
        conn.close()
        flash('咨询提交成功，医生会尽快回复您！')
        return redirect('/my_consultations')

    cursor.execute("SELECT id, name, title, specialty FROM doctors")
    doctors = cursor.fetchall()
    conn.close()
    return render_template('consult.html', doctors=doctors)

@app.route('/my_consultations')
def my_consultations():
    if 'user_id' not in session:
        return redirect('/login')

    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT c.*, d.name AS doctor_name, d.title AS doctor_title
        FROM consultations c
        JOIN doctors d ON c.doctor_id = d.id
        WHERE c.user_id = %s
        ORDER BY c.created_at DESC
    """, (session['user_id'],))
    consultations = cursor.fetchall()
    conn.close()
    return render_template('my_consultations.html', consultations=consultations)

@app.route('/my_appointments')
def my_appointments():
    if 'user_id' not in session:
        return redirect('/login')

    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT a.*, u.username AS patient_name, d.name AS doctor_name, 
               d.title AS doctor_title, d.department, d.specialty,
               ds.start_time, ds.end_time, a.status AS appointment_status,
               a.payment_time, a.payment_method, a.amount
        FROM appointments a
        JOIN users u ON a.user_id = u.id
        JOIN doctors d ON a.doctor_id = d.id
        JOIN doctor_schedules ds ON a.schedule_id = ds.id
        WHERE a.user_id = %s
        ORDER BY a.created_at DESC
    """, (session['user_id'],))
    appointments = cursor.fetchall()
    
    # 获取统计数据
    cursor.execute("""
        SELECT 
            COUNT(*) as total_appointments,
            SUM(CASE WHEN a.status = 'paid' THEN 1 ELSE 0 END) as paid_appointments,
            SUM(CASE WHEN a.status = 'completed' THEN 1 ELSE 0 END) as completed_appointments,
            SUM(CASE WHEN ds.start_time >= NOW() THEN 1 ELSE 0 END) as upcoming_appointments,
            SUM(a.amount) as total_amount
        FROM appointments a
        JOIN doctor_schedules ds ON a.schedule_id = ds.id
        WHERE a.user_id = %s AND a.status != 'pending'
    """, (session['user_id'],))
    stats = cursor.fetchone()
    
    conn.close()

    return render_template('my_appointments.html', 
                               appointments=appointments, 
                               stats=stats, 
                               current_time=datetime.now())


@app.route('/appointments', methods=['GET'])
def appointments():
    if 'user_id' not in session:
        return redirect('/login')

    user_role = session.get('role')
    
    # 医生角色：查看自己的预约记录
    if user_role == 'doctor':
        return doctor_appointments()
    
    # 普通用户角色：预约医生
    department = request.args.get('department', '')
    date = request.args.get('date', '')
    sort_by = request.args.get('sort', 'time')

    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)

    # 获取科室列表
    cursor.execute("SELECT DISTINCT department FROM doctors ORDER BY department")
    departments = [d['department'] for d in cursor.fetchall()]

    # 构建查询 - 默认显示未来30天的所有排班
    current_time = datetime.now()
    max_date = current_time + timedelta(days=30)
    
    query = """
            SELECT ds.*, d.name, d.title, d.specialty, d.department
            FROM doctor_schedules ds
            JOIN doctors d ON ds.doctor_id = d.id
            WHERE ds.start_time >= %s 
              AND ds.start_time <= %s
              AND ds.available_appointments > 0 
            """
    params = [current_time.strftime('%Y-%m-%d %H:%M:%S'), max_date.strftime('%Y-%m-%d %H:%M:%S')]

    if department:
        query += " AND d.department = %s"
        params.append(department)

    if date:
        query += " AND DATE(ds.start_time) = %s"
        params.append(date)

    # 排序
    if sort_by == 'popularity':
        query += " ORDER BY (ds.max_appointments - ds.available_appointments) DESC, ds.start_time ASC"
    else:
        query += " ORDER BY ds.start_time ASC, d.department, d.name"

    cursor.execute(query, params)
    schedules = cursor.fetchall()
    
    # 计算统计数据
    unique_doctors = list(set([s['name'] for s in schedules]))
    available_slots = sum([s['available_appointments'] for s in schedules])
    
    # 准备模板数据
    today = current_time.strftime('%Y-%m-%d')
    max_date_str = max_date.strftime('%Y-%m-%d')

    conn.close()

    # 根据角色返回不同的模板
    template_name = 'patient_appointments.html' if user_role != 'doctor' else 'doctor_appointments_view.html'
    
    return render_template(template_name,
                           schedules=schedules,
                           departments=departments,
                           selected_department=department,
                           selected_date=date,
                           unique_doctors=unique_doctors,
                           available_slots=available_slots,
                           today=today,
                           max_date=max_date_str)


@app.route('/appointments/complete/<int:appointment_id>', methods=['POST'])
@doctor_required
def complete_appointment(appointment_id):
    """医生标记预约为已完成"""
    user_id = session['user_id']
    
    try:
        conn = mysql.connector.connect(**db_config)
        cursor = conn.cursor(dictionary=True)
        
        # 验证预约是否属于当前医生
        cursor.execute("""
            SELECT a.*, d.user_id as doctor_user_id 
            FROM appointments a
            JOIN doctors d ON a.doctor_id = d.id
            WHERE a.id = %s
        """, (appointment_id,))
        appointment = cursor.fetchone()
        
        if not appointment:
            return jsonify({"status": "error", "message": "预约记录不存在"}), 404
        
        if appointment['doctor_user_id'] != user_id:
            return jsonify({"status": "error", "message": "无权限操作此预约"}), 403
        
        if appointment['status'] != 'paid':
            return jsonify({"status": "error", "message": "只能标记已支付的预约为完成"}), 400
        
        # 更新预约状态为已完成
        cursor.execute("""
            UPDATE appointments 
            SET status = 'completed' 
            WHERE id = %s
        """, (appointment_id,))
        
        conn.commit()
        conn.close()
        
        return jsonify({"status": "success", "message": "预约已标记为完成"})
        
    except Exception as e:
        if conn:
            conn.rollback()
            conn.close()
        return jsonify({"status": "error", "message": f"操作失败: {str(e)}"}), 500


@app.route('/appointments/book', methods=['POST'])
def book_appointment():
    if 'user_id' not in session:
        return redirect('/login')

    schedule_id = request.form['schedule_id']

    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)

    try:
        cursor.execute("""
                       SELECT *
                       FROM doctor_schedules
                       WHERE id = %s
                         AND available_appointments > 0
                           FOR UPDATE
                       """, (schedule_id,))
        schedule = cursor.fetchone()

        if not schedule:
            flash("该排班不可预约或已约满", "danger")
            return redirect('/appointments')

        cursor.execute("""
                       SELECT *
                       FROM appointments
                       WHERE user_id = %s
                         AND schedule_id = %s
                       """, (session['user_id'], schedule_id))
        existing = cursor.fetchone()

        if existing:
            flash("您已预约该时段，请勿重复预约", "warning")
            return redirect('/appointments')

        order_no = generate_order_no()
        cursor.execute("""
                       INSERT INTO appointments
                           (user_id, doctor_id, schedule_id, order_no, status, amount)
                       VALUES (%s, %s, %s, %s, %s, %s)
                       """, (session['user_id'], schedule['doctor_id'], schedule_id, order_no, 'pending', 50))

        cursor.execute("""
                       UPDATE doctor_schedules
                       SET available_appointments = available_appointments - 1
                       WHERE id = %s
                       """, (schedule_id,))

        conn.commit()
        return redirect(f'/payment/{order_no}')

    except mysql.connector.Error as e:
        conn.rollback()
        flash(f"预约失败: {str(e)}", "danger")
        return redirect('/appointments')
    finally:
        conn.close()


@app.route('/doctor/consultations')
def doctor_consultations():
    if session.get('role') != 'doctor':
        flash("只有医生可访问")
        return redirect('/login')

    user_id = session['user_id']
    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)

    # ✅ 查找这个医生账号绑定的医生信息
    cursor.execute("SELECT id FROM doctors WHERE user_id = %s", (user_id,))
    doctor = cursor.fetchone()

    if not doctor:
        flash("未绑定医生信息，请联系管理员")
        return redirect('/doctors')

    doctor_id = doctor['id']

    # ✅ 查找所有咨询他的记录
    cursor.execute("""
        SELECT c.*, u.username AS patient_name
        FROM consultations c
        JOIN users u ON c.user_id = u.id
        WHERE c.doctor_id = %s
        ORDER BY c.created_at DESC
    """, (doctor_id,))
    consultations = cursor.fetchall()
    conn.close()

    return render_template("doctor_consultations.html", consultations=consultations)

# 新增医疗预约与排班功能
@app.route('/doctor/schedules', methods=['GET', 'POST'])
@doctor_required
def manage_schedules():
    if request.method == 'POST':
        start_time = request.form['start_time']
        end_time = request.form['end_time']
        max_appointments = int(request.form['max_appointments'])

        conn = mysql.connector.connect(**db_config)
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT id FROM doctors WHERE user_id = %s", (session['user_id'],))
        doctor = cursor.fetchone()

        if not doctor:
            flash("未找到医生信息", "danger")
            return redirect('/doctor/schedules')

        if check_schedule_conflict(doctor['id'], start_time, end_time):
            flash("该时间段已有排班，请选择其他时间", "danger")
            return redirect('/doctor/schedules')

        cursor.execute("""
                       INSERT INTO doctor_schedules
                       (doctor_id, start_time, end_time, max_appointments, available_appointments)
                       VALUES (%s, %s, %s, %s, %s)
                       """, (doctor['id'], start_time, end_time, max_appointments, max_appointments))
        conn.commit()
        conn.close()
        flash("排班添加成功", "success")
        return redirect('/doctor/schedules')

    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT id FROM doctors WHERE user_id = %s", (session['user_id'],))
    doctor = cursor.fetchone()

    if not doctor:
        flash("未找到医生信息", "danger")
        return redirect('/dashboard')

    cursor.execute("""
                   SELECT *
                   FROM doctor_schedules
                   WHERE doctor_id = %s
                     AND start_time >= %s
                   ORDER BY start_time ASC
                   """, (doctor['id'], datetime.now().strftime('%Y-%m-%d %H:%M:%S')))
    schedules = cursor.fetchall()
    conn.close()

    return render_template('doctor_schedules.html', schedules=schedules)

@app.route('/admin/doctors')
@admin_required
def manage_doctors():
    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM doctors")
    doctors = cursor.fetchall()
    conn.close()
    return render_template('doctors_manage.html', doctors=doctors)


@app.route('/doctors/delete/<int:doctor_id>')
def delete_doctor(doctor_id):
    if session.get('role') != 'admin':
        flash("无权限操作")
        return redirect('/doctors')

    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor()
    cursor.execute("DELETE FROM doctors WHERE id = %s", (doctor_id,))
    conn.commit()
    conn.close()
    flash("医生信息已删除")
    return redirect('/doctors')

@app.route('/doctors/edit/<int:doctor_id>', methods=['POST'])
def edit_doctor(doctor_id):
    if session.get('role') != 'admin':
        flash("无权限操作")
        return redirect('/doctors')

    title = request.form['title']
    specialty = request.form['specialty']
    hospital = request.form['hospital']
    department = request.form['department']
    contact = request.form['contact']

    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE doctors 
        SET  title = %s, specialty = %s, hospital = %s, department = %s, contact = %s 
        WHERE id = %s
    """, (title, specialty, hospital, department, contact, doctor_id))

    conn.commit()
    conn.close()
    flash("医生信息已修改")
    return redirect('/doctors')

@app.route('/doctor/reply/<int:id>', methods=['POST'])
def doctor_reply(id):
    if session.get('role') != 'doctor':
        flash("无权限")
        return redirect('/login')

    reply = request.form.get('reply')
    if not reply:
        flash("回复内容不能为空")
        return redirect('/doctor/consultations')

    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor()

    # 正确地更新回复和回复时间
    cursor.execute("""
        UPDATE consultations 
        SET doctor_reply = %s, replied_at = %s 
        WHERE id = %s
    """, (reply, datetime.now(), id))

    # 积分加 15 分给医生账号
    cursor.execute("UPDATE users SET points = points + 15 WHERE id = %s", (session['user_id'],))

    conn.commit()
    conn.close()

    flash("已成功回复")
    return redirect('/doctor/consultations')


@app.route('/doctor/profile')
def doctor_profile():
    if session.get('role') != 'doctor':
        flash("非医生用户无法访问该页面")
        return redirect('/login')

    user_id = session.get('user_id')

    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM doctors WHERE user_id = %s", (user_id,))
    doctor = cursor.fetchone()
    conn.close()

    if not doctor:
        flash("尚未填写医生信息，请前往填写")
        return redirect('/doctors')

    return render_template('doctor_profile.html', doctor=doctor)

@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if not session.get('user_id'):
        return redirect('/login')

    user_id = session['user_id']
    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)

    if request.method == 'POST':
        if 'avatar' in request.files:
            file = request.files['avatar']
            if file and allowed_file(file.filename):
                filename = secure_filename(f"user_{user_id}." + file.filename.rsplit('.', 1)[1])
                filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                file.save(filepath)
                cursor.execute("UPDATE users SET avatar = %s WHERE id = %s", (filename, user_id))
                conn.commit()
                session['avatar'] = filename
                flash("头像更新成功")
                return redirect('/profile')

    cursor.execute("SELECT username, role, avatar, points FROM users WHERE id = %s", (user_id,))
    user = cursor.fetchone()

    # ✅ 确保页面渲染也有最新 session 数据
    if user and user.get('avatar'):
        session['avatar'] = user['avatar']

    conn.close()
    return render_template("profile.html", user=user)


@app.route('/change_password', methods=['GET', 'POST'])
def change_password():
    if not session.get('user_id'):
        return redirect('/login')

    user_id = session['user_id']
    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)

    if request.method == 'POST':
        current = request.form.get('current_password')
        new = request.form.get('new_password')
        confirm = request.form.get('confirm_password')

        # 获取当前用户密码
        cursor.execute("SELECT password FROM users WHERE id = %s", (user_id,))
        user = cursor.fetchone()

        if not user:
            flash("用户不存在")
            return redirect('/logout')

        # 校验旧密码
        if not check_password_hash(user['password'], current):
            flash("当前密码不正确")
            return redirect('/change_password')

        if new != confirm:
            flash("新密码与确认不一致")
            return redirect('/change_password')

        # 更新密码
        cursor.execute("UPDATE users SET password = %s WHERE id = %s", (generate_password_hash(new), user_id))
        conn.commit()
        conn.close()

        flash("密码修改成功，请重新登录")
        return redirect('/logout')

    conn.close()
    return render_template('change_password.html')


@app.route('/payment/<order_no>')
def payment(order_no):
    if 'user_id' not in session:
        return redirect('/login')

    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
                   SELECT a.*, d.name AS doctor_name, ds.start_time
                   FROM appointments a
                            JOIN doctors d ON a.doctor_id = d.id
                            JOIN doctor_schedules ds ON a.schedule_id = ds.id
                   WHERE a.order_no = %s
                     AND a.user_id = %s
                   """, (order_no, session['user_id']))
    appointment = cursor.fetchone()
    conn.close()

    if not appointment:
        flash("未找到预约记录", "danger")
        return redirect('/appointments')

    if appointment['status'] != 'pending':
        flash("该预约已完成支付", "info")
        return redirect('/my_appointments')

    return render_template('payment.html',
                           appointment=appointment,
                           alipay_config=PAYMENT_CONFIG['alipay'],
                           wechatpay_config=PAYMENT_CONFIG['wechatpay'])

@app.route('/payment/callback/<payment_type>', methods=['POST', 'GET'])
def payment_callback(payment_type):
    # 支持GET请求用于测试支付成功页面
    if request.method == 'GET':
        flash("支付成功！预约已确认，请按时就诊。", "success")
        return redirect('/my_appointments')
    
    order_no = request.form.get('out_trade_no')

    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor()

    try:
        cursor.execute("""
                       UPDATE appointments
                       SET status         = 'paid',
                           payment_time   = %s,
                           payment_method = %s
                       WHERE order_no = %s
                       """, (datetime.now(), payment_type, order_no))

        cursor.execute("SELECT user_id FROM appointments WHERE order_no = %s", (order_no,))
        user_id = cursor.fetchone()[0]
        # add_points(user_id, 20, "完成医疗预约支付")

        conn.commit()
        
        # 返回成功页面而不是JSON
        flash("支付成功！预约已确认，获得20积分奖励。", "success")
        return redirect('/my_appointments')
    except Exception as e:
        conn.rollback()
        flash(f"支付处理失败: {str(e)}", "danger")
        return redirect('/my_appointments')
    finally:
        conn.close()

# 管理员查看所有医生排班
@app.route('/admin/schedules')
@admin_required
def admin_schedules():
    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)
    
    # 获取筛选条件
    doctor_id = request.args.get('doctor_id', '')
    date = request.args.get('date', '')
    status = request.args.get('status', '')
    
    # 构建查询
    query = """
        SELECT ds.*, d.name AS doctor_name, d.department, d.title
        FROM doctor_schedules ds
        JOIN doctors d ON ds.doctor_id = d.id
        WHERE 1=1
    """
    params = []
    
    if doctor_id:
        query += " AND ds.doctor_id = %s"
        params.append(doctor_id)
    
    if date:
        query += " AND DATE(ds.start_time) = %s"
        params.append(date)
    
    if status:
        current_time = datetime.now()
        if status == 'available':
            query += " AND ds.available_appointments > 0 AND ds.start_time > %s"
            params.append(current_time)
        elif status == 'full':
            query += " AND ds.available_appointments = 0"
        elif status == 'expired':
            query += " AND ds.start_time < %s"
            params.append(current_time)
    
    query += " ORDER BY ds.start_time DESC"
    
    cursor.execute(query, params)
    schedules = cursor.fetchall()
    
    # 获取所有医生列表用于筛选和添加
    cursor.execute("SELECT id, name, department FROM doctors ORDER BY department, name")
    doctors = cursor.fetchall()
    
    conn.close()
    
    return render_template('admin_schedules.html', 
                           schedules=schedules, 
                           doctors=doctors,
                           current_time=datetime.now())

# 新增排班
@app.route('/admin/schedules/add', methods=['POST'])
@admin_required
def add_schedule():
    try:
        conn = mysql.connector.connect(**db_config)
        cursor = conn.cursor()
        
        doctor_id = request.form['doctor_id']
        start_time = request.form['start_time']
        end_time = request.form['end_time']
        max_appointments = int(request.form['max_appointments'])
        
        # 检查时间冲突
        if check_schedule_conflict(doctor_id, start_time, end_time):
            flash("该时间段已有排班，请选择其他时间", "danger")
            return redirect('/admin/schedules')
        
        cursor.execute("""
            INSERT INTO doctor_schedules 
            (doctor_id, start_time, end_time, max_appointments, available_appointments)
            VALUES (%s, %s, %s, %s, %s)
        """, (doctor_id, start_time, end_time, max_appointments, max_appointments))
        
        conn.commit()
        flash("排班添加成功", "success")
        
    except Exception as e:
        flash(f"添加失败: {str(e)}", "danger")
    finally:
        if conn:
            conn.close()
    
    return redirect('/admin/schedules')

# 编辑排班
@app.route('/admin/schedules/edit', methods=['POST'])
@admin_required
def edit_schedule():
    try:
        conn = mysql.connector.connect(**db_config)
        cursor = conn.cursor()
        
        schedule_id = request.form['schedule_id']
        doctor_id = request.form['doctor_id']
        start_time = request.form['start_time']
        end_time = request.form['end_time']
        max_appointments = int(request.form['max_appointments'])
        available_appointments = int(request.form['available_appointments'])
        
        # 验证可用预约数不能超过最大预约数
        if available_appointments > max_appointments:
            flash("可用预约数不能超过最大预约数", "danger")
            return redirect('/admin/schedules')
        
        cursor.execute("""
            UPDATE doctor_schedules 
            SET doctor_id = %s, start_time = %s, end_time = %s, 
                max_appointments = %s, available_appointments = %s
            WHERE id = %s
        """, (doctor_id, start_time, end_time, max_appointments, available_appointments, schedule_id))
        
        conn.commit()
        flash("排班修改成功", "success")
        
    except Exception as e:
        flash(f"修改失败: {str(e)}", "danger")
    finally:
        if conn:
            conn.close()
    
    return redirect('/admin/schedules')

# 删除排班
@app.route('/admin/schedules/delete/<int:schedule_id>')
@admin_required
def delete_schedule(schedule_id):
    try:
        conn = mysql.connector.connect(**db_config)
        cursor = conn.cursor()
        
        # 检查是否有预约记录
        cursor.execute("SELECT COUNT(*) as count FROM appointments WHERE schedule_id = %s", (schedule_id,))
        appointment_count = cursor.fetchone()[0]
        
        if appointment_count > 0:
            flash("该排班已有预约记录，无法删除", "danger")
        else:
            cursor.execute("DELETE FROM doctor_schedules WHERE id = %s", (schedule_id,))
            conn.commit()
            flash("排班删除成功", "success")
        
    except Exception as e:
        flash(f"删除失败: {str(e)}", "danger")
    finally:
        if conn:
            conn.close()
    
    return redirect('/admin/schedules')

# 清理过期排班
@app.route('/admin/schedules/clear_expired')
@admin_required
def clear_expired_schedules():
    try:
        conn = mysql.connector.connect(**db_config)
        cursor = conn.cursor()
        
        # 删除过期且无预约的排班
        cursor.execute("""
            DELETE FROM doctor_schedules 
            WHERE start_time < NOW() 
            AND id NOT IN (SELECT DISTINCT schedule_id FROM appointments)
        """)
        
        deleted_count = cursor.rowcount
        conn.commit()
        flash(f"已清理 {deleted_count} 条过期排班记录", "success")
        
    except Exception as e:
        flash(f"清理失败: {str(e)}", "danger")
    finally:
        if conn:
            conn.close()
    
    return redirect('/admin/schedules')

# 批量添加排班
@app.route('/admin/schedules/batch_add', methods=['POST'])
@admin_required
def batch_add_schedules():
    try:
        conn = mysql.connector.connect(**db_config)
        cursor = conn.cursor()
        
        doctor_ids = request.form.getlist('doctor_ids')
        start_date = request.form['start_date']
        end_date = request.form['end_date']
        time_slots = request.form.getlist('time_slots')
        max_appointments = int(request.form['max_appointments'])
        
        if not doctor_ids:
            flash("请至少选择一个医生", "danger")
            return redirect('/admin/schedules')
        
        if not time_slots:
            flash("请至少选择一个时段", "danger")
            return redirect('/admin/schedules')
        
        from datetime import datetime, timedelta
        
        start = datetime.strptime(start_date, '%Y-%m-%d')
        end = datetime.strptime(end_date, '%Y-%m-%d')
        
        added_count = 0
        current_date = start
        
        while current_date <= end:
            for doctor_id in doctor_ids:
                for time_slot in time_slots:
                    if time_slot == 'morning':
                        slot_start = current_date.replace(hour=9, minute=0, second=0)
                        slot_end = current_date.replace(hour=12, minute=0, second=0)
                    elif time_slot == 'afternoon':
                        slot_start = current_date.replace(hour=14, minute=0, second=0)
                        slot_end = current_date.replace(hour=17, minute=0, second=0)
                    
                    # 检查是否已存在相同时间的排班
                    cursor.execute("""
                        SELECT COUNT(*) FROM doctor_schedules 
                        WHERE doctor_id = %s AND start_time = %s
                    """, (doctor_id, slot_start))
                    
                    if cursor.fetchone()[0] == 0:
                        cursor.execute("""
                            INSERT INTO doctor_schedules 
                            (doctor_id, start_time, end_time, max_appointments, available_appointments)
                            VALUES (%s, %s, %s, %s, %s)
                        """, (doctor_id, slot_start, slot_end, max_appointments, max_appointments))
                        added_count += 1
            
            current_date += timedelta(days=1)
        
        conn.commit()
        flash(f"成功批量添加 {added_count} 个排班", "success")
        
    except Exception as e:
        flash(f"批量添加失败: {str(e)}", "danger")
    finally:
        if conn:
            conn.close()
    
    return redirect('/admin/schedules')

@app.route('/admin/quick_add_schedules')
@admin_required
def quick_add_schedules():
    """管理员快速添加排班"""
    try:
        conn = mysql.connector.connect(**db_config)
        cursor = conn.cursor(dictionary=True)
        
        # 获取医生列表
        cursor.execute("SELECT id, name, department FROM doctors LIMIT 10")
        doctors = cursor.fetchall()
        
        if not doctors:
            flash("没有找到医生记录，请先添加医生", "warning")
            return redirect('/admin/schedules')
        
        # 为每个医生添加未来一周的排班
        from datetime import timedelta
        
        added_count = 0
        for doctor in doctors:
            doctor_id = doctor['id']
            for day_offset in range(1, 8):  # 未来7天
                date = datetime.now() + timedelta(days=day_offset)
                
                # 检查是否已经存在该日期的排班
                cursor.execute("""
                    SELECT COUNT(*) as count FROM doctor_schedules 
                    WHERE doctor_id = %s AND DATE(start_time) = %s
                """, (doctor_id, date.date()))
                
                if cursor.fetchone()['count'] > 0:
                    continue  # 跳过已存在排班的日期
                
                # 上午排班
                morning_start = date.replace(hour=9, minute=0, second=0, microsecond=0)
                morning_end = date.replace(hour=12, minute=0, second=0, microsecond=0)
                
                cursor.execute("""
                    INSERT INTO doctor_schedules 
                    (doctor_id, start_time, end_time, max_appointments, available_appointments)
                    VALUES (%s, %s, %s, %s, %s)
                """, (doctor_id, morning_start, morning_end, 6, 6))
                added_count += 1
                
                # 下午排班
                afternoon_start = date.replace(hour=14, minute=0, second=0, microsecond=0)
                afternoon_end = date.replace(hour=17, minute=0, second=0, microsecond=0)
                
                cursor.execute("""
                    INSERT INTO doctor_schedules 
                    (doctor_id, start_time, end_time, max_appointments, available_appointments)
                    VALUES (%s, %s, %s, %s, %s)
                """, (doctor_id, afternoon_start, afternoon_end, 4, 4))
                added_count += 1
        
        conn.commit()
        conn.close()
        
        if added_count > 0:
            flash(f"成功为 {len(doctors)} 位医生添加了 {added_count} 个排班", "success")
        else:
            flash("所有医生的未来7天排班已存在，无需重复添加", "info")
        
        return redirect('/admin/schedules')
        
    except Exception as e:
        flash(f"添加排班失败: {str(e)}", "danger")
        return redirect('/admin/schedules')


@app.route('/checkin', methods=['POST'])
def daily_checkin():
    if 'user_id' not in session:
        return jsonify({'status': 'error', 'message': '请先登录'}), 401

    today = datetime.now().date()

    try:
        conn = mysql.connector.connect(**db_config)
        cursor = conn.cursor()

        # 检查今天是否已签到
        cursor.execute("""
            SELECT id FROM user_checkins 
            WHERE user_id = %s AND checkin_date = %s
        """, (session['user_id'], today))

        if cursor.fetchone():
            return jsonify({'status': 'error', 'message': '今天已经签到过了'}), 400

        # 记录签到
        cursor.execute("""
            INSERT INTO user_checkins (user_id, checkin_date)
            VALUES (%s, %s)
        """, (session['user_id'], today))

        # 增加积分
        cursor.execute("""
            UPDATE users SET points = points + 5 
            WHERE id = %s
        """, (session['user_id'],))

        conn.commit()
        return jsonify({
            'status': 'success',
            'message': '签到成功，获得5积分',
            'points': get_user_points(session['user_id'])
        })
    except Exception as e:
        conn.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if conn:
            conn.close()


@app.route('/point_store')
def point_store():
    if 'user_id' not in session:
        return redirect('/login')

    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)

    # 获取商品列表
    cursor.execute("SELECT * FROM point_products WHERE stock > 0 ORDER BY points_required")
    products = cursor.fetchall()

    # 获取用户积分
    cursor.execute("SELECT points FROM users WHERE id = %s", (session['user_id'],))
    user_points = cursor.fetchone()['points']

    conn.close()

    return render_template('point_store.html',
                           products=products,
                           user_points=user_points)


@app.route('/redeem/<int:product_id>', methods=['POST'])
def redeem_product(product_id):
    if 'user_id' not in session:
        return jsonify({'status': 'error', 'message': '请先登录'}), 401

    try:
        conn = mysql.connector.connect(**db_config)
        cursor = conn.cursor(dictionary=True)

        # 获取商品信息
        cursor.execute("""
            SELECT * FROM point_products 
            WHERE id = %s AND stock > 0
            FOR UPDATE
        """, (product_id,))
        product = cursor.fetchone()

        if not product:
            return jsonify({'status': 'error', 'message': '商品不存在或已售罄'}), 400

        # 获取用户积分
        cursor.execute("""
            SELECT points FROM users 
            WHERE id = %s
            FOR UPDATE
        """, (session['user_id'],))
        user = cursor.fetchone()

        if user['points'] < product['points_required']:
            return jsonify({'status': 'error', 'message': '积分不足'}), 400

        # 扣除积分
        cursor.execute("""
            UPDATE users SET points = points - %s 
            WHERE id = %s
        """, (product['points_required'], session['user_id']))

        # 减少库存
        cursor.execute("""
            UPDATE point_products 
            SET stock = stock - 1 
            WHERE id = %s
        """, (product_id,))

        # 记录兑换
        cursor.execute("""
            INSERT INTO point_redemptions 
            (user_id, product_id, points_used, status)
            VALUES (%s, %s, %s, 'completed')
        """, (session['user_id'], product_id, product['points_required']))

        conn.commit()
        return jsonify({
            'status': 'success',
            'message': '兑换成功',
            'remaining_points': user['points'] - product['points_required']
        })
    except Exception as e:
        conn.rollback()
        return jsonify({'status': 'error', 'message': str(e)}), 500
    finally:
        if conn:
            conn.close()


@app.route('/disease_query', methods=['GET', 'POST'])
def disease_query():
    query_result = None
    query_error = None
    if request.method == 'POST':
        query = request.form.get('query').strip()
        if query:
            conn = mysql.connector.connect(**db_config)
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SELECT * FROM disease_final WHERE diseaseName LIKE %s", (f'%{query}%',))
            result = cursor.fetchone()
            conn.close()
            if result:
                query_result = result
            else:
                query_error = "未找到相关疾病信息。"
        else:
            query_error = "请输入疾病名称。"
    return render_template('disease_query.html', query_result=query_result, query_error=query_error)

@app.route('/admin_dashboard')
def admin_dashboard():
    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor(dictionary=True)

    # 1. 统计卡片
    cursor.execute("SELECT COUNT(*) AS total_records FROM health_records")
    total_records = cursor.fetchone()['total_records']
    cursor.execute("SELECT COUNT(*) AS total_users FROM users")
    total_users = cursor.fetchone()['total_users']
    cursor.execute("""
        SELECT COUNT(*) AS high_bp_count FROM (
            SELECT hr.user_id, MAX(hr.record_date) latest FROM health_records hr GROUP BY hr.user_id
        ) latest
        JOIN health_records h ON h.user_id = latest.user_id AND h.record_date = latest.latest
        WHERE CAST(SUBSTRING_INDEX(h.blood_pressure, '/', 1) AS UNSIGNED) >= 140
    """)
    high_bp_count = cursor.fetchone()['high_bp_count']

    # 2. 每月体检次数
    cursor.execute("""
        SELECT MONTH(record_date) AS month, COUNT(*) AS count
        FROM health_records
        WHERE record_date >= DATE_SUB(CURDATE(), INTERVAL 3 MONTH)
        GROUP BY month ORDER BY month
    """)
    monthly = cursor.fetchall()

    # 3. 积分排行
    cursor.execute("SELECT username, points FROM users ORDER BY points DESC LIMIT 10")
    rank_list = cursor.fetchall()

    # 4. 日新增用户近7天
    cursor.execute("""
        SELECT DATE(create_time) AS day, COUNT(*) AS count
        FROM users
        WHERE create_time >= DATE_SUB(CURDATE(), INTERVAL 7 DAY)
        GROUP BY day ORDER BY day
    """)
    user_daily = cursor.fetchall()
    for d in user_daily:
        d['day'] = d['day'].strftime('%Y-%m-%d')

    # 5. 月度新增用户
    cursor.execute("""
        SELECT MONTH(create_time) AS month, COUNT(*) AS count
        FROM users
        WHERE create_time >= DATE_SUB(CURDATE(), INTERVAL 3 MONTH)
        GROUP BY month ORDER BY month
    """)
    user_monthly = cursor.fetchall()

    # 6. 高危用户分级
    cursor.execute("""
        SELECT u.username, h.blood_pressure, h.record_date,
        CASE
          WHEN CAST(SUBSTRING_INDEX(h.blood_pressure, '/', 1) AS UNSIGNED) >= 160 THEN '重度'
          WHEN CAST(SUBSTRING_INDEX(h.blood_pressure, '/', 1) AS UNSIGNED) >= 150 THEN '中度'
          WHEN CAST(SUBSTRING_INDEX(h.blood_pressure, '/', 1) AS UNSIGNED) >= 140 THEN '轻度'
          ELSE '正常'
        END AS risk_level
        FROM (
            SELECT user_id, MAX(record_date) latest FROM health_records GROUP BY user_id
        ) latest
        JOIN health_records h ON h.user_id = latest.user_id AND h.record_date = latest.latest
        JOIN users u ON u.id = h.user_id
        WHERE CAST(SUBSTRING_INDEX(h.blood_pressure, '/', 1) AS UNSIGNED) >= 140
        ORDER BY h.record_date DESC LIMIT 20
    """)
    risk_users = cursor.fetchall()

    conn.close()

    return render_template("admin_dashboard.html",
                           total_records=total_records,
                           total_users=total_users,
                           high_bp_count=high_bp_count,
                           rank_list=rank_list,
                           monthly=monthly,
                           user_daily=user_daily,
                           user_monthly=user_monthly,
                           risk_users=risk_users)



def get_user_points(user_id):
    conn = mysql.connector.connect(**db_config)
    cursor = conn.cursor()
    cursor.execute("SELECT points FROM users WHERE id = %s", (user_id,))
    points = cursor.fetchone()[0]
    conn.close()
    return points

if __name__ == '__main__':
    app.run(debug=True)

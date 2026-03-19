from bs4 import BeautifulSoup
import requests
import re
import os
import pymysql
from pymysql.cursors import DictCursor


# ===================== 数据库配置 =====================
db_config = {
    'host': 'localhost',      # 数据库地址
    'user': 'root',           # 数据库用户名
    'password': '2005lyLY?',  # 数据库密码
    'database': 'test', # 数据库名称，可自行修改
    'charset': 'utf8mb4'      # 支持中文和特殊字符
}


def ask_url(url):
    head = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/87.0.4280.67 Safari/537.36 Edg/87.0.664.47"
    }
    try:
        r = requests.get(url, headers=head, timeout=30)
        r.raise_for_status()
        r.encoding = 'utf-8'
        return r.text
    except Exception as e:
        print(f"请求失败: {url}, 错误: {e}")
        return ""


def get_data(base_url):
    data_list = []

    # 遍历每一页（根据实际情况调整页码范围）
    for i in range(1, 30):  # 先测试前5页
        url = f"{base_url}p{i}/" if i > 1 else base_url  # 处理第一页URL
        print(f"正在抓取: {url}")
        html = ask_url(url)
        if not html:
            continue

        soup = BeautifulSoup(html, 'html.parser')

        # 遍历每一种疾病
        for item in soup.find_all('div', class_="result_item"):
            if not item.div or not item.div.p or not item.div.p.span:
                continue

            # 确认是疾病项
            if item.div.p.span.string == "疾病":
                # 获取疾病名称和详情页链接
                disease_link = item.div.p.a
                if not disease_link:
                    continue

                data = {
                    'diseaseName': disease_link.string,
                    'diseaseAlias': item.div.p.i.get_text(strip=True) if item.div.p.i else "",
                    'siteOfOnset': [],
                    'infectivity': "",
                    'multiplePopulation': "",
                    'complication': [],
                    'registrationDepartment': [],
                    'clinicalExamination': [],
                    'commonDrugs': []
                }

                # 访问详情页获取更多信息
                sub_url = disease_link.attrs.get("href", "")
                if not sub_url.startswith("http"):
                    sub_url = "https://jbk.39.net" + sub_url  # 补全URL

                sub_html = ask_url(sub_url)
                if sub_html:
                    sub_soup = BeautifulSoup(sub_html, 'html.parser')
                    parse_disease_detail(sub_soup, data)

                data_list.append(data)

    return data_list


def parse_disease_detail(sub_soup, data):
    """解析疾病详情页"""
    # 解析基本信息块
    information_ul = sub_soup.find('ul', class_="information_ul")
    if information_ul:
        for detail in information_ul.find_all('li'):
            if not detail.i:
                continue

            label = detail.i.string
            if label == '发病部位：':
                data['siteOfOnset'] = [a.string for a in detail.span.find_all('a')]
            elif label == '传染性：':
                data['infectivity'] = detail.span.string
            elif label == '多发人群：':
                data['multiplePopulation'] = detail.span.string
            elif label == '并发症：':
                data['complication'] = [a.string for a in detail.span.find_all('a')]
            elif label == '挂号科室：':
                data['registrationDepartment'] = [a.string for a in detail.span.find_all('a')]
            elif label == '临床检查：':
                data['clinicalExamination'] = [a.string for a in detail.span.find_all('a')]

    # 解析底部药品信息
    information_ul1 = sub_soup.find('ul', class_="information_ul information_ul_bottom")
    if information_ul1:
        for detail in information_ul1.find_all('li'):
            if detail.i and detail.i.string == '常用药品：':
                data['commonDrugs'] = [a.string for a in detail.span.find_all('a')]


def init_mysql_table():
    """初始化 MySQL 数据表 disease"""
    try:
        conn = pymysql.connect(**db_config)
        with conn.cursor() as cursor:
            create_table_sql = """
            CREATE TABLE IF NOT EXISTS disease (
                id INT AUTO_INCREMENT PRIMARY KEY,
                diseaseName VARCHAR(255),
                diseaseAlias VARCHAR(255),
                siteOfOnset TEXT,
                infectivity VARCHAR(255),
                multiplePopulation VARCHAR(255),
                complication TEXT,
                registrationDepartment TEXT,
                clinicalExamination TEXT,
                commonDrugs TEXT
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
            """
            cursor.execute(create_table_sql)
        conn.commit()
        print("MySQL 表 'disease' 已初始化（或已存在）。")
    except Exception as e:
        print(f"初始化 MySQL 表失败: {e}")
    finally:
        if 'conn' in locals() and conn.open:
            conn.close()


def save_to_mysql(data_list):
    """将数据保存到 MySQL 数据库"""
    if not data_list:
        print("没有数据可保存。")
        return

    try:
        conn = pymysql.connect(**db_config)
        with conn.cursor() as cursor:
            insert_sql = """
            INSERT INTO disease (
                diseaseName, diseaseAlias, siteOfOnset, infectivity,
                multiplePopulation, complication, registrationDepartment,
                clinicalExamination, commonDrugs
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
            for data in data_list:
                # 将列表转换为字符串，用分号分隔
                siteOfOnset_str = "; ".join(data['siteOfOnset']) if data['siteOfOnset'] else ""
                complication_str = "; ".join(data['complication']) if data['complication'] else ""
                registrationDepartment_str = "; ".join(data['registrationDepartment']) if data['registrationDepartment'] else ""
                clinicalExamination_str = "; ".join(data['clinicalExamination']) if data['clinicalExamination'] else ""
                commonDrugs_str = "; ".join(data['commonDrugs']) if data['commonDrugs'] else ""

                values = (
                    data['diseaseName'],
                    data['diseaseAlias'],
                    siteOfOnset_str,
                    data['infectivity'],
                    data['multiplePopulation'],
                    complication_str,
                    registrationDepartment_str,
                    clinicalExamination_str,
                    commonDrugs_str
                )
                cursor.execute(insert_sql, values)
        conn.commit()
        print(f"成功保存 {len(data_list)} 条数据到 MySQL 数据库。")
    except Exception as e:
        print(f"保存到 MySQL 失败: {e}")
    finally:
        if 'conn' in locals() and conn.open:
            conn.close()


if __name__ == "__main__":
    base_url = "https://jbk.39.net/bw/jizhenke/"  # 急诊科疾病列表页

    print("开始爬取急诊科疾病数据...")
    data_list = get_data(base_url)
    print(f"\n共获取到 {len(data_list)} 条疾病数据")

    if data_list:
        # 初始化数据库表
        init_mysql_table()

        # 保存到 MySQL
        save_to_mysql(data_list)
    else:
        print("警告: 没有获取到任何数据，请检查:")
        print("1. 目标网站是否可访问")
        print("2. 页面结构是否已变化")
        print("3. 是否需要添加请求头或代理")
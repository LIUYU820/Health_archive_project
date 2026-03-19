import requests
from bs4 import BeautifulSoup
import time
import re
import pymysql
from pymysql.cursors import DictCursor

# ===================== 数据库配置 =====================
db_config = {
    'host': 'localhost',  # 数据库地址
    'user': 'root',  # 数据库用户名
    'password': '2005lyLY?',  # 数据库密码
    'database': 'test',  # 数据库名称，可自行修改
    'charset': 'utf8mb4'  # 支持中文和特殊字符
}


def get_html(url):
    """获取网页HTML内容"""
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/87.0.4280.67 Safari/537.36 Edg/87.0.664.47'
    }
    try:
        response = requests.get(url, headers=headers, timeout=30)
        response.raise_for_status()
        response.encoding = 'utf-8'
        return response.text
    except Exception as e:
        print(f"获取页面失败: {url} - 错误: {e}")
        return ""


def get_all_disease_links():
    """获取所有疾病链接"""
    base_url = "https://jbk.39.net/bw/"
    disease_links = []

    # 尝试获取多页内容
    max_pages = 100  # 设置最大页数
    for page_num in range(1, max_pages + 1):
        if page_num == 1:
            url = base_url
        else:
            url = f"{base_url}p{page_num}/"  # 构造分页URL

        print(f"正在访问页面: {url}")
        html = get_html(url)
        if not html:
            print(f"无法获取页面: {url}，可能已到达最后一页")
            break

        soup = BeautifulSoup(html, 'html.parser')
        result_items = soup.find_all('div', class_='result_item')

        if not result_items:
            print(f"页面 {url} 中没有找到疾病链接，可能已到达最后一页")
            break

        for item in result_items:
            disease_link = item.find('a', href=True)
            if disease_link and 'title' in disease_link.attrs:
                disease_name = disease_link['title']
                disease_url = disease_link['href']
                if not disease_url.startswith('http'):
                    disease_url = "https://jbk.39.net" + disease_url
                disease_links.append(disease_url)
                print(f"找到疾病链接: {disease_url} - 名称: {disease_name}")

    disease_links = list(set(disease_links))
    print(f"共找到{len(disease_links)}个疾病链接")
    return disease_links


def get_detailed_page_url(disease_url):
    """获取详细页面的URL"""
    html = get_html(disease_url)
    if not html:
        return disease_url

    soup = BeautifulSoup(html, 'html.parser')
    detailed_link = soup.find('a', string=lambda t: t and '详细' in str(t))
    if detailed_link and 'href' in detailed_link.attrs:
        detailed_url = detailed_link['href']
        if not detailed_url.startswith('http'):
            detailed_url = "https://jbk.39.net" + detailed_url
        print(f"找到详细页面URL: {detailed_url}")
        return detailed_url
    return disease_url


def get_disease_data(disease_url):
    """获取单个疾病的完整数据"""
    detailed_url = get_detailed_page_url(disease_url)
    print(f"正在访问详细疾病页面: {detailed_url}")
    html = get_html(detailed_url)
    if not html:
        return None

    soup = BeautifulSoup(html, 'html.parser')
    data = {
        'diseaseName': '',
        'diseaseAlias': '',
        'diseaseDescription': '',
        'relatedSymptoms': [],
        'treatmentMethods': [],
        'treatmentCycle': '',
        'treatmentCost': '',
        'bestVisitTime': '',
        'visitDuration': '',
        'followUpFrequency': '',
        'preVisitPreparation': ''
    }

    # 提取疾病名称和简介
    disease_title = soup.find('p', class_='disease_title')
    if disease_title:
        data['diseaseName'] = disease_title.get_text(strip=True).replace('简介', '').strip()

    introduction = soup.find('p', class_='introduction')
    if introduction:
        data['diseaseDescription'] = introduction.get_text(strip=True)

    # 尝试从基本信息部分提取数据
    basic_info_section = soup.find('p', class_='disease_title', string=lambda t: t and '基本信息' in str(t))
    if basic_info_section:
        information_ul = basic_info_section.find_next_sibling('ul', class_='information_ul')
        if information_ul:
            for li in information_ul.find_all('li'):
                if not li.find('i'):
                    continue

                label = li.find('i').get_text(strip=True)
                value_span = li.find('span')

                if not value_span:
                    continue

                if label == '别名：':
                    data['diseaseAlias'] = value_span.get_text(strip=True)
                elif label == '相关症状：':
                    symptoms = [a.get_text(strip=True) for a in value_span.find_all('a')]
                    data['relatedSymptoms'] = symptoms
                elif label == '治疗方法：':
                    methods = [a.get_text(strip=True) for a in value_span.find_all('a')]
                    data['treatmentMethods'] = methods
                elif label == '治疗周期：':
                    data['treatmentCycle'] = value_span.get_text(strip=True)  # 这里有错误
                elif label == '挂号科室：':
                    # 这个字段被移除了，所以不处理
                    pass
                elif label == '治疗费用：':
                    data['treatmentCost'] = value_span.get_text(strip=True)
                elif label == '典型症状：':
                    symptoms = [a.get_text(strip=True) for a in value_span.find_all('a')]
                    data['relatedSymptoms'].extend(symptoms)
                elif label == '临床检查：':
                    # 这个字段被移除了，所以不处理
                    pass
                elif label == '常用药品：':
                    # 这个字段被移除了，所以不处理
                    pass

    # 如果基本信息部分没有找到足够数据，尝试从基本知识部分提取
    if not data['diseaseAlias']:
        basic_knowledge_section = soup.find('p', class_='disease_title',
                                            string=lambda t: t and ('基本知识' in str(t) or '早泄基本知识' in str(t)))
        if basic_knowledge_section:
            disease_basic = basic_knowledge_section.find_next_sibling('ul', class_='disease_basic')
            if disease_basic:
                for li in disease_basic.find_all('li'):
                    if not li.find('span', class_='disease_basic_tit'):
                        continue

                    label = li.find('span', class_='disease_basic_tit').get_text(strip=True)
                    value_span = li.find('span', class_='disease_basic_txt')

                    if not value_span:
                        continue

                    if label == '别名：':
                        data['diseaseAlias'] = value_span.get_text(strip=True)
                    elif label == '相关症状：':
                        symptoms = [a.get_text(strip=True) for a in value_span.find_all('a')]
                        data['relatedSymptoms'] = symptoms
                    elif label == '并发疾病：':
                        # 这个字段被移除了，所以不处理
                        pass

    # 如果基本知识部分也没有找到足够数据，尝试从诊疗知识部分提取
    if not data['treatmentMethods'] or not data['treatmentCost'] or not data['treatmentCycle']:
        treatment_knowledge_section = soup.find('p', class_='disease_title', string=lambda t: t and (
                '诊疗知识' in str(t) or '早泄诊疗知识' in str(t)))
        if treatment_knowledge_section:
            disease_basic = treatment_knowledge_section.find_next_sibling('ul', class_='disease_basic')
            if disease_basic:
                for li in disease_basic.find_all('li'):
                    if not li.find('span', class_='disease_basic_tit'):
                        continue

                    label = li.find('span', class_='disease_basic_tit').get_text(strip=True)
                    value_span = li.find('span', class_='disease_basic_txt')

                    if not value_span:
                        continue

                    if label == '治疗方法：':
                        methods = [a.get_text(strip=True) for a in value_span.find_all('a')]
                        data['treatmentMethods'] = methods
                    elif label == '治疗费用：':
                        data['treatmentCost'] = value_span.get_text(strip=True)
                    elif label == '治疗周期：':
                        data['treatmentCycle'] = value_span.get_text(strip=True)
                    # 这些字段被移除了，所以不处理
                    # elif label == '就诊科室：':
                    # elif label == '相关检查：':
                    # elif label == '常用药品：':

    # 如果医院必看部分没有找到足够数据，尝试从医院必看部分提取
    if not data['bestVisitTime'] or not data['visitDuration'] or not data['followUpFrequency']:
        hospital_info_section = soup.find('p', class_='disease_title',
                                          string=lambda t: t and ('医院必看' in str(t) or '早泄去医院必看' in str(t)))
        if hospital_info_section:
            disease_basic = hospital_info_section.find_next_sibling('ul', class_='disease_basic')
            if disease_basic:
                for li in disease_basic.find_all('li'):
                    if not li.find('span', class_='disease_basic_tit'):
                        continue

                    label = li.find('span', class_='disease_basic_tit').get_text(strip=True)
                    value_span = li.find('span', class_='disease_basic_txt')

                    if not value_span:
                        continue

                    if label == '最佳就诊时间：':
                        data['bestVisitTime'] = value_span.get_text(strip=True)
                    elif label == '就诊时长：':
                        data['visitDuration'] = value_span.get_text(strip=True)
                    elif label == '复诊频率/治疗周期：':
                        data['followUpFrequency'] = value_span.get_text(strip=True)
                    elif label == '就诊前准备：':
                        data['preVisitPreparation'] = value_span.get_text(strip=True)

    return data


def init_mysql_table():
    """初始化 MySQL 数据表 disease_final"""
    try:
        conn = pymysql.connect(**db_config)
        with conn.cursor() as cursor:
            # 创建 disease_final 表
            create_table_sql = """
                               CREATE TABLE IF NOT EXISTS disease_final \
                               ( \
                                   id \
                                   INT \
                                   AUTO_INCREMENT \
                                   PRIMARY \
                                   KEY, \
                                   diseaseName \
                                   VARCHAR \
                               ( \
                                   255 \
                               ),
                                   diseaseAlias VARCHAR \
                               ( \
                                   255 \
                               ),
                                   diseaseDescription TEXT,
                                   relatedSymptoms TEXT,
                                   treatmentMethods TEXT,
                                   treatmentCycle VARCHAR \
                               ( \
                                   255 \
                               ),
                                   treatmentCost VARCHAR \
                               ( \
                                   255 \
                               ),
                                   bestVisitTime VARCHAR \
                               ( \
                                   255 \
                               ),
                                   visitDuration VARCHAR \
                               ( \
                                   255 \
                               ),
                                   followUpFrequency VARCHAR \
                               ( \
                                   255 \
                               ),
                                   preVisitPreparation TEXT
                                   ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4; \
                               """
            cursor.execute(create_table_sql)
        conn.commit()
        print("MySQL 表 'disease_final' 已初始化（或已存在）。")
    except Exception as e:
        print(f"初始化 MySQL 表失败: {e}")
    finally:
        if 'conn' in locals() and conn.open:
            conn.close()


def save_to_mysql(data_list):
    """将数据保存到 MySQL 数据库的 disease_final 表"""
    if not data_list:
        print("没有数据可保存。")
        return

    try:
        conn = pymysql.connect(**db_config)
        with conn.cursor() as cursor:
            # 由于数据中包含列表类型的字段(如relatedSymptoms, treatmentMethods)，需要转换为字符串存储
            insert_sql = """
                         INSERT INTO disease_final (diseaseName, diseaseAlias, diseaseDescription, \
                                                    relatedSymptoms, treatmentMethods, treatmentCycle, \
                                                    treatmentCost, bestVisitTime, visitDuration, \
                                                    followUpFrequency, preVisitPreparation) \
                         VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) \
                         """
            for data in data_list:
                # 将列表转换为字符串，用分号分隔
                related_symptoms_str = "; ".join(data['relatedSymptoms']) if data['relatedSymptoms'] else ""
                treatment_methods_str = "; ".join(data['treatmentMethods']) if data['treatmentMethods'] else ""

                values = (
                    data['diseaseName'],
                    data['diseaseAlias'],
                    data['diseaseDescription'],  # 确保这个字段存在
                    related_symptoms_str,
                    treatment_methods_str,
                    data['treatmentCycle'],
                    data['treatmentCost'],
                    data['bestVisitTime'],
                    data['visitDuration'],
                    data['followUpFrequency'],
                    data['preVisitPreparation']
                )
                cursor.execute(insert_sql, values)
        conn.commit()
        print(f"成功保存 {len(data_list)} 条数据到 MySQL 数据库的 disease_final 表。")
    except Exception as e:
        print(f"保存到 MySQL 失败: {e}")
    finally:
        if 'conn' in locals() and conn.open:
            conn.close()


if __name__ == "__main__":
    print("开始爬取39健康网疾病百科数据...")

    # 获取所有疾病链接
    print("正在获取所有疾病链接...")
    disease_links = get_all_disease_links()

    if not disease_links:
        print("警告: 没有找到任何疾病链接，可能是页面结构已更改或网站有反爬机制")
    else:
        # 爬取每个疾病的数据
        data_list = []
        for i, link in enumerate(disease_links, 1):
            print(f"\n正在爬取第{i}/{len(disease_links)}个疾病: {link}")
            disease_data = get_disease_data(link)
            if disease_data:
                data_list.append(disease_data)
            # 避免请求过于频繁
            time.sleep(1)

        # 保存数据到MySQL的disease_final表
        init_mysql_table()  # 初始化数据库表
        save_to_mysql(data_list)  # 保存数据到MySQL
    print("爬取完成。")
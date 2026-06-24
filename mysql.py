import pymysql
from pymysql.err import OperationalError
from pathlib import Path
import json
from typing import Dict, List


def load_db_config(path: Path = Path("config/db.json")) -> Dict:
    cfg = json.loads(path.read_text(encoding="utf-8"))
    return cfg


def connect(cfg: Dict):
    return pymysql.connect(
        host=cfg.get("host", "127.0.0.1"),
        port=int(cfg.get("port", 3306)),
        user=cfg.get("user"),
        password=cfg.get("password"),
        database=cfg.get("database"),
        charset="utf8mb4",
        autocommit=False,
    )


def init_schema(cfg: Dict):
    try:
        cnx = connect(cfg)
    except OperationalError as err:
        # try to create database if missing
        if "Unknown database" in str(err) or getattr(err, 'args', None):
            tmp = pymysql.connect(host=cfg.get("host"), user=cfg.get("user"), password=cfg.get("password"), charset="utf8mb4")
            cur_tmp = tmp.cursor()
            cur_tmp.execute(f"CREATE DATABASE IF NOT EXISTS `{cfg.get('database')}` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
            cur_tmp.close()
            tmp.close()
            cnx = connect(cfg)
        else:
            raise

    cur = cnx.cursor()
    # create tables
    cur.execute(
        """
    CREATE TABLE IF NOT EXISTS documents (
      id BIGINT AUTO_INCREMENT PRIMARY KEY,
      url TEXT,
      domain VARCHAR(255),
      lang VARCHAR(64),
      created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """
    )

    cur.execute(
        """
    CREATE TABLE IF NOT EXISTS paragraphs (
      id BIGINT AUTO_INCREMENT PRIMARY KEY,
      document_id BIGINT,
      paragraph TEXT,
      FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """
    )

    cnx.commit()
    cur.close()
    cnx.close()


def save_document(cfg: Dict, url: str, domain: str, lang: str, paragraphs: List[str]):
    cnx = connect(cfg)
    cur = cnx.cursor()
    insert_doc = "INSERT INTO documents (url, domain, lang) VALUES (%s, %s, %s)"
    cur.execute(insert_doc, (url, domain, lang))
    doc_id = cur.lastrowid
    if paragraphs:
        insert_para = "INSERT INTO paragraphs (document_id, paragraph) VALUES (%s, %s)"
        cur.executemany(insert_para, [(doc_id, p) for p in paragraphs])
    cnx.commit()
    cur.close()
    cnx.close()

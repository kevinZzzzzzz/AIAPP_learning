"""
企业级 Hybrid RAG 知识库服务（MySQL 原文存储 + SHA256 去重切片 + 部门权限前置过滤 Pre-filtering）
==================================================================================================
核心特性：
1. 从 MySQL `kb_documents` + `kb_document_chunks` 加载生效切片，构建 BM25 + Bi-gram 向量 RRF 融合索引；
2. **Pre-filtering 权限隔离**：检索时先按当前用户的 `role` 与 `dept_id` 过滤可见切片（普通 OPS 员工搜不到 FINANCE 财务机密文档）；
3. **SHA-256 防重入库**：上传新文档时计算 `file_sha256` 防止重复入库，每个切片记录 `content_hash`。
"""
from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from typing import Any, Dict, List, Tuple

from app.core.security import CurrentUser
from app.db.models import KBDocument, KBDocumentChunk
from app.db.mysql import SessionLocal


class EnterpriseRAGService:
    def __init__(self) -> None:
        self.chunks: List[Dict[str, Any]] = []
        self.tokens_list: List[List[str]] = []
        self.vecs_list: List[Counter] = []
        self.idf: Dict[str, float] = {}
        self.avg_dl: float = 1.0

    @staticmethod
    def _tokenize(text: str) -> List[str]:
        lowered = text.lower()
        en = re.findall(r"[a-z0-9_]+", lowered)
        zh = re.findall(r"[\u4e00-\u9fff]", lowered)
        bigrams = [zh[i] + zh[i + 1] for i in range(len(zh) - 1)]
        return en + zh + bigrams

    def reload_index(self) -> int:
        """从 MySQL 读取所有 active 切片并重建内存混合检索索引"""
        with SessionLocal() as db:
            docs_map = {
                d.doc_uid: d
                for d in db.query(KBDocument).filter(KBDocument.parse_status == "INDEXED").all()
            }
            raw_chunks = (
                db.query(KBDocumentChunk)
                .filter(KBDocumentChunk.is_active.is_(True))
                .order_by(KBDocumentChunk.doc_uid, KBDocumentChunk.chunk_index)
                .all()
            )

            loaded: List[Dict[str, Any]] = []
            for ch in raw_chunks:
                parent_doc = docs_map.get(ch.doc_uid)
                if not parent_doc:
                    continue
                loaded.append(
                    {
                        "chunk_uid": ch.chunk_uid,
                        "doc_uid": ch.doc_uid,
                        "title": parent_doc.title,
                        "category": parent_doc.category,
                        "dept_id": parent_doc.dept_id,
                        "section_path": ch.section_path or parent_doc.title,
                        "content": ch.content,
                    }
                )

        self.chunks = loaded
        self.tokens_list = [
            self._tokenize(f"{c['title']} {c['category']} {c['content']}") for c in self.chunks
        ]
        n = max(len(self.chunks), 1)
        self.avg_dl = sum(len(t) for t in self.tokens_list) / n if self.tokens_list else 1.0

        df: Counter = Counter()
        for toks in self.tokens_list:
            for tok in set(toks):
                df[tok] += 1
        self.idf = {tok: math.log(1.0 + (n - freq + 0.5) / (freq + 0.5)) for tok, freq in df.items()}
        self.vecs_list = [Counter(toks) for toks in self.tokens_list]
        return len(self.chunks)

    @staticmethod
    def _cosine(c1: Counter, c2: Counter) -> float:
        if not c1 or not c2:
            return 0.0
        dot = sum(v * c2.get(k, 0) for k, v in c1.items())
        n1 = math.sqrt(sum(v * v for v in c1.values()))
        n2 = math.sqrt(sum(v * v for v in c2.values()))
        return dot / (n1 * n2) if n1 and n2 else 0.0

    def search(self, query: str, user: CurrentUser, top_k: int = 3) -> List[Dict[str, Any]]:
        """执行带部门权限 Pre-filtering 的 BM25 + 向量 RRF 混合检索"""
        if not self.chunks:
            self.reload_index()
        if not self.chunks:
            return []

        # 1. Pre-filtering 标量权限前置过滤：admin 可见全部部门，普通角色仅可见 ALL 与自身所在部门
        allowed_indices: List[int] = []
        for idx, ch in enumerate(self.chunks):
            if user.role == "admin" or ch["dept_id"] in ("ALL", user.dept_id):
                allowed_indices.append(idx)

        if not allowed_indices:
            return []

        q_toks = self._tokenize(query)
        q_vec = Counter(q_toks)
        k1, b = 1.5, 0.75

        bm25_scores: List[Tuple[int, float]] = []
        vec_scores: List[Tuple[int, float]] = []

        for idx in allowed_indices:
            toks = self.tokens_list[idx]
            tf = Counter(toks)
            dl = max(len(toks), 1)
            score = 0.0
            for qt in set(q_toks):
                if qt in tf:
                    idf = self.idf.get(qt, 0.1)
                    f = tf[qt]
                    score += idf * (f * (k1 + 1.0)) / (f + k1 * (1.0 - b + b * dl / self.avg_dl))
            bm25_scores.append((idx, score))
            vec_scores.append((idx, self._cosine(q_vec, self.vecs_list[idx])))

        bm25_order = [idx for idx, _ in sorted(bm25_scores, key=lambda x: x[1], reverse=True)]
        vec_order = [idx for idx, _ in sorted(vec_scores, key=lambda x: x[1], reverse=True)]

        rrf_k = 20
        results: List[Dict[str, Any]] = []
        for idx in allowed_indices:
            r_b = bm25_order.index(idx) + 1
            r_v = vec_order.index(idx) + 1
            rrf = round(1.0 / (rrf_k + r_b) + 1.0 / (rrf_k + r_v), 4)
            ch = self.chunks[idx]
            results.append(
                {
                    "chunk_uid": ch["chunk_uid"],
                    "doc_uid": ch["doc_uid"],
                    "title": ch["title"],
                    "dept_id": ch["dept_id"],
                    "section_path": ch["section_path"],
                    "content": ch["content"],
                    "rrf_score": rrf,
                }
            )

        results.sort(key=lambda x: x["rrf_score"], reverse=True)
        return results[: max(1, min(top_k, 5))]

    def list_documents(self, user: CurrentUser) -> List[Dict[str, Any]]:
        with SessionLocal() as db:
            docs = db.query(KBDocument).order_by(KBDocument.id.asc()).all()
            output: List[Dict[str, Any]] = []
            for d in docs:
                accessible = user.role == "admin" or d.dept_id in ("ALL", user.dept_id)
                output.append(
                    {
                        "doc_uid": d.doc_uid,
                        "title": d.title,
                        "category": d.category,
                        "dept_id": d.dept_id,
                        "chunk_count": d.chunk_count,
                        "accessible": accessible,
                    }
                )
            return output

    def ingest_document(self, title: str, category: str, dept_id: str, content: str) -> Dict[str, Any]:
        """计算 SHA-256 防重切分段落写入 MySQL，并实时热更新混合索引"""
        cleaned = content.strip()
        file_hash = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()

        with SessionLocal() as db:
            dup = db.query(KBDocument).filter(KBDocument.file_sha256 == file_hash).first()
            if dup:
                return {
                    "ok": False,
                    "error": f"检测到相同内容文档已存在（{dup.doc_uid}: {dup.title}），SHA-256 去重拦截已跳过重复向量化。",
                }

            next_num = db.query(KBDocument).count() + 1
            doc_uid = f"DOC-{next_num:02d}"
            while db.query(KBDocument).filter(KBDocument.doc_uid == doc_uid).first():
                next_num += 1
                doc_uid = f"DOC-{next_num:02d}"

            paragraphs = [p.strip() for p in re.split(r"\n\s*\n", cleaned) if p.strip()]
            if not paragraphs:
                paragraphs = [cleaned]

            db.add(
                KBDocument(
                    doc_uid=doc_uid,
                    tenant_id="default",
                    dept_id=dept_id,
                    title=title.strip(),
                    category=category.strip() or "企业规范",
                    file_sha256=file_hash,
                    parse_status="INDEXED",
                    chunk_count=len(paragraphs),
                )
            )

            for i, para in enumerate(paragraphs):
                db.add(
                    KBDocumentChunk(
                        chunk_uid=f"{doc_uid}_CHK_{i + 1:02d}",
                        doc_uid=doc_uid,
                        chunk_index=i + 1,
                        section_path=f"{title.strip()} > 第{i + 1}段",
                        content=para,
                        token_count=max(10, int(len(para) * 0.65)),
                        content_hash=hashlib.sha256(para.encode("utf-8")).hexdigest(),
                        is_active=True,
                    )
                )
            db.commit()

        total_chunks = self.reload_index()
        return {"ok": True, "doc_uid": doc_uid, "chunks_added": len(paragraphs), "total_chunks": total_chunks}


rag_service = EnterpriseRAGService()

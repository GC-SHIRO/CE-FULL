# 修改时间：2026-06-03
# 代码说明：文旅项目 CRUD 路由，含归属校验与项目档案字段维护
"""本文件定义项目 CRUD 路由。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..deps import get_current_user, get_db
from ..errors import bad_request, not_found
from ..models import Project, User
from ..schemas import (
    CreateProjectPayload,
    OkResponse,
    PatchProjectPayload,
    ProjectListResponse,
    ProjectWrapper,
    project_to_schema,
)

router = APIRouter(prefix="/api/projects", tags=["projects"])


def _get_owned(db: Session, user: User, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None or project.user_id != user.id:
        raise not_found()
    return project


def _clean_text(value: str | None) -> str:
    return (value or "").strip()


@router.get("", response_model=ProjectListResponse)
def list_projects(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectListResponse:
    rows = (
        db.query(Project)
        .filter(Project.user_id == user.id)
        .order_by(Project.updated_at.desc())
        .all()
    )
    return ProjectListResponse(items=[project_to_schema(row) for row in rows])


@router.post("", response_model=ProjectWrapper)
def create_project(
    payload: CreateProjectPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectWrapper:
    name = _clean_text(payload.name)
    if not name:
        raise bad_request("项目名称不能为空。")
    project = Project(
        user_id=user.id,
        name=name,
        type=_clean_text(payload.type),
        location=_clean_text(payload.location),
        stage=_clean_text(payload.stage),
        description=_clean_text(payload.description),
        profile_json=payload.profile or {},
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return ProjectWrapper(project=project_to_schema(project))


@router.get("/{project_id}", response_model=ProjectWrapper)
def get_project(
    project_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectWrapper:
    project = _get_owned(db, user, project_id)
    return ProjectWrapper(project=project_to_schema(project))


@router.patch("/{project_id}", response_model=ProjectWrapper)
def patch_project(
    project_id: str,
    payload: PatchProjectPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectWrapper:
    project = _get_owned(db, user, project_id)
    patch = payload.model_dump(exclude_unset=True)
    if "name" in patch:
        name = _clean_text(payload.name)
        if not name:
            raise bad_request("项目名称不能为空。")
        project.name = name
    if "type" in patch:
        project.type = _clean_text(payload.type)
    if "location" in patch:
        project.location = _clean_text(payload.location)
    if "stage" in patch:
        project.stage = _clean_text(payload.stage)
    if "description" in patch:
        project.description = _clean_text(payload.description)
    if "profile" in patch:
        project.profile_json = payload.profile or {}
    db.add(project)
    db.commit()
    db.refresh(project)
    return ProjectWrapper(project=project_to_schema(project))


@router.delete("/{project_id}", response_model=OkResponse)
def delete_project(
    project_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OkResponse:
    project = _get_owned(db, user, project_id)
    db.delete(project)
    db.commit()
    return OkResponse(ok=True)

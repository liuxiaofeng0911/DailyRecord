"""Immich API 客户端：只封装日记需要的少量接口。"""

import asyncio
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from ..config import settings
from ..services.timeutil import to_shanghai


class ImmichError(RuntimeError):
    pass


class ImmichClient:
    def __init__(self, base_url: str | None = None, api_key: str | None = None) -> None:
        self.base_url = (base_url or settings.immich_url).rstrip("/")
        self.api_key = api_key or settings.immich_api_key

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.api_key)

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            headers={"x-api-key": self.api_key, "accept": "application/json"},
            timeout=httpx.Timeout(60.0, connect=5.0),
            # 照片库与 Ollama 一样属于内网服务，不走宿主机系统代理（NAS/家庭网络常见代理配置）
            trust_env=False,
        )

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        if not self.configured:
            raise ImmichError("Immich 未配置")
        try:
            async with self._client() as client:
                response = await client.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise ImmichError(f"Immich 连接失败: {exc}") from exc
        if response.status_code >= 400:
            detail = (response.text or "").strip().replace("\n", " ")[:300]
            raise ImmichError(
                f"Immich {method} {path} 返回 {response.status_code}"
                + (f": {detail}" if detail else "")
            )
        content_type = response.headers.get("content-type", "")
        if content_type.startswith("application/json"):
            return response.json()
        return response.content

    async def about(self) -> dict:
        return await self._request("GET", "/api/server/about")

    async def search_assets(
        self, taken_after: datetime, taken_before: datetime, size: int = 200
    ) -> list[dict]:
        payload = {
            "takenAfter": taken_after.isoformat() + "Z",
            "takenBefore": taken_before.isoformat() + "Z",
            "size": min(size, 1000),
            "page": 1,
            "withExif": True,
            "withPeople": True,
        }
        data = await self._request("POST", "/api/search/metadata", json=payload)
        items = (data.get("assets") or {}).get("items") or []
        return [self._normalize(item) for item in items]

    async def list_people(
        self, page: int = 1, size: int = 100, with_hidden: bool = False
    ) -> dict:
        """Immich 人物分页列表：{people, hasNextPage, total, hidden}。"""
        params = {"page": max(page, 1), "size": min(max(size, 1), 1000)}
        if with_hidden:
            params["withHidden"] = "true"
        data = await self._request("GET", "/api/people", params=params)
        if not isinstance(data, dict):
            return {"people": [], "hasNextPage": False, "total": 0, "hidden": 0}
        people = [
            self._normalize_person(item)
            for item in (data.get("people") or [])
            if isinstance(item, dict) and item.get("id")
        ]
        return {
            "people": [item for item in people if item["id"]],
            "hasNextPage": bool(data.get("hasNextPage")),
            "total": int(data.get("total") or 0),
            "hidden": int(data.get("hidden") or 0),
        }

    async def person_thumbnail(self, person_id: str) -> tuple[bytes, str]:
        async with self._client() as client:
            response = await client.get(f"/api/people/{person_id}/thumbnail")
        if response.status_code >= 400:
            raise ImmichError(f"获取人物头像失败: {response.status_code}")
        return response.content, response.headers.get("content-type", "image/jpeg")

    async def update_person_name(self, person_id: str, name: str) -> None:
        await self._request("PUT", f"/api/people/{person_id}", json={"name": name})

    async def get_asset(self, asset_id: str) -> dict:
        return self._normalize(await self._request("GET", f"/api/assets/{asset_id}"))

    async def thumbnail(self, asset_id: str, size: str = "preview") -> tuple[bytes, str]:
        last_status = 0
        for attempt in range(3):
            async with self._client() as client:
                response = await client.get(
                    f"/api/assets/{asset_id}/thumbnail", params={"size": size}
                )
            if response.status_code < 400:
                return response.content, response.headers.get("content-type", "image/jpeg")
            last_status = response.status_code
            if response.status_code != 404 or attempt == 2:
                break
            # 刚上传的资产可能还在生成缩略图，短暂重试
            await asyncio.sleep(0.4)
        raise ImmichError(f"获取缩略图失败: {last_status}")

    async def original(self, asset_id: str) -> tuple[bytes, str]:
        async with self._client() as client:
            response = await client.get(f"/api/assets/{asset_id}/original")
        if response.status_code >= 400:
            raise ImmichError(f"获取原图失败: {response.status_code}")
        return response.content, response.headers.get(
            "content-type", "application/octet-stream"
        )

    async def update_description(self, asset_id: str, description: str) -> None:
        await self._request(
            "PUT", "/api/assets", json={"ids": [asset_id], "description": description}
        )

    async def delete_asset(self, asset_id: str) -> None:
        await self._request("DELETE", "/api/assets", json={"ids": [asset_id]})

    async def create_admin_user(self, email: str, name: str, password: str) -> dict:
        return await self._request(
            "POST",
            "/api/admin/users",
            json={
                "email": email,
                "name": name,
                "password": password,
                "isAdmin": False,
                "shouldChangePassword": False,
            },
        )

    async def update_admin_user(self, user_id: str, password: str) -> dict:
        return await self._request(
            "PUT",
            f"/api/admin/users/{user_id}",
            json={"password": password, "shouldChangePassword": False},
        )

    async def list_admin_users(self) -> list[dict]:
        data = await self._request("GET", "/api/admin/users")
        return data if isinstance(data, list) else []

    async def login(self, email: str, password: str) -> dict:
        """用账号密码换取 Immich access token（仅开通阶段在内存中使用）。"""
        url = f"{self.base_url}/api/auth/login"
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=5.0), trust_env=False
        ) as client:
            response = await client.post(url, json={"email": email, "password": password})
        if response.status_code >= 400:
            raise ImmichError(f"Immich 登录失败: {response.status_code}")
        return response.json()

    async def create_api_key(
        self, access_token: str, name: str, permissions: list[str]
    ) -> str:
        url = f"{self.base_url}/api/api-keys"
        headers = {"Authorization": f"Bearer {access_token}", "accept": "application/json"}
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=5.0), trust_env=False
        ) as client:
            response = await client.post(
                url, headers=headers, json={"name": name, "permissions": permissions}
            )
        if response.status_code >= 400:
            raise ImmichError(f"Immich 创建 API Key 失败: {response.status_code}")
        secret = (response.json() or {}).get("secret")
        if not secret:
            raise ImmichError("Immich 未返回 API Key")
        return secret

    async def create_album(self, album_name: str) -> dict:
        return await self._request(
            "POST", "/api/albums", json={"albumName": album_name, "assetIds": []}
        )

    async def upload_asset(
        self, filename: str, content: bytes, mime_type: str, taken_at: datetime, album_id: str = ""
    ) -> dict:
        if not self.configured:
            raise ImmichError("Immich 未配置")
        stamp = taken_at.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        data = {
            "deviceAssetId": f"dailyrecord-{filename}-{stamp}",
            "deviceId": "dailyrecord",
            "fileCreatedAt": stamp,
            "fileModifiedAt": stamp,
            "isFavorite": "false",
        }
        files = {"assetData": (filename, content, mime_type or "application/octet-stream")}
        asset = await self._request("POST", "/api/assets", data=data, files=files)
        asset_id = asset.get("id") if isinstance(asset, dict) else None
        if not asset_id:
            raise ImmichError("Immich 未返回资产 ID")
        # Immich v1.135 的上传接口只返回 {id, status}，EXIF/时间需再查资产详情
        if not isinstance(asset, dict) or (
            not asset.get("exifInfo") and not asset.get("type")
        ):
            try:
                asset = await self._request("GET", f"/api/assets/{asset_id}")
            except ImmichError:
                asset = {"id": asset_id}
        target_album = album_id or settings.immich_album_id
        if target_album:
            try:
                await self._request(
                    "PUT",
                    f"/api/albums/{target_album}/assets",
                    json={"ids": [asset_id]},
                )
            except ImmichError:
                pass
        normalized = self._normalize(asset)
        if not normalized.get("id"):
            normalized["id"] = asset_id
        if not normalized.get("taken_at"):
            normalized["taken_at"] = taken_at
        return normalized

    @staticmethod
    def _geo_number(value: Any, integer_digits: int) -> Decimal | None:
        if value is None or value == "":
            return None
        try:
            number = Decimal(str(value))
        except (InvalidOperation, ValueError):
            return None
        if integer_digits == 9:
            if not (Decimal("-90") <= number <= Decimal("90")):
                return None
            return number.quantize(Decimal("0.000001"))
        if not (Decimal("-180") <= number <= Decimal("180")):
            return None
        return number.quantize(Decimal("0.000001"))

    @staticmethod
    def _normalize_geo(exif: dict) -> dict:
        """把 Immich EXIF 的地址与坐标整理成 photo 的地点字段。"""
        city = str(exif.get("city") or "").strip()[:64]
        parts: list[str] = []
        for raw in (city, exif.get("state"), exif.get("country")):
            part = str(raw or "").strip()
            if part and part not in parts:
                parts.append(part)
        latitude = ImmichClient._geo_number(exif.get("latitude"), 9)
        longitude = ImmichClient._geo_number(exif.get("longitude"), 10)
        return {
            "city": city or None,
            "place": (" · ".join(parts)[:128] or None),
            "latitude": latitude,
            "longitude": longitude,
            "geo_state": (
                "ok" if city or (latitude is not None and longitude is not None) else "none"
            ),
        }

    @staticmethod
    def _normalize_person(item: dict) -> dict:
        return {
            "id": str(item.get("id") or ""),
            "name": str(item.get("name") or "").strip()[:64],
            "hidden": bool(item.get("isHidden")),
        }

    @staticmethod
    def _normalize(item: dict) -> dict:
        exif = item.get("exifInfo") or {}
        raw_taken = (
            item.get("localDateTime")
            or exif.get("dateTimeOriginal")
            or item.get("fileCreatedAt")
        )
        taken_at = None
        if raw_taken:
            try:
                parsed = datetime.fromisoformat(str(raw_taken).replace("Z", "+00:00"))
                taken_at = to_shanghai(parsed)
            except ValueError:
                taken_at = None
        people = [
            ImmichClient._normalize_person(person)
            for person in (item.get("people") or [])
            if isinstance(person, dict) and person.get("id")
        ]
        return {
            "id": item.get("id") or "",
            "type": item.get("type", "IMAGE"),
            "mime_type": item.get("originalMimeType") or exif.get("mimeType") or "",
            "taken_at": taken_at,
            "description": item.get("description") or "",
            "original_file_name": item.get("originalFileName") or "",
            "people": people,
            **ImmichClient._normalize_geo(exif),
        }

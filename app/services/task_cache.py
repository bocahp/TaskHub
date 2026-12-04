import hashlib
import json
import logging
from typing import Any
from uuid import UUID

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)


class TaskCache:
    KEY_PREFIX = "taskhub:tasks"

    def __init__(
        self,
        redis: Redis,
        *,
        ttl_seconds: int = 60,
    ) -> None:
        self.redis = redis
        self.ttl_seconds = ttl_seconds

    @classmethod
    def _version_key(cls, project_id: UUID) -> str:
        return f"{cls.KEY_PREFIX}:project:{project_id}:version"

    @classmethod
    def _cache_key(
        cls,
        project_id: UUID,
        identity: dict[str, Any],
        generation: str,
    ) -> str:
        serialized = json.dumps(
            identity,
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        )

        digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()

        return f"{cls.KEY_PREFIX}:project:{project_id}:version:{generation}:{digest}"

    @staticmethod
    def _decode_response(value: str | bytes | None) -> str | None:
        if value is None:
            return None

        if isinstance(value, bytes):
            return value.decode("utf-8")

        return value

    async def get(
        self,
        project_id: UUID,
        identity: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str | None]:
        version_key = self._version_key(project_id)
        generation: str | None = None

        try:
            # Read the generation before and after cache access.
            # Retry when a concurrent mutation changes the version.
            for _ in range(2):
                generation_before = (
                    self._decode_response(await self.redis.get(version_key)) or "0"
                )

                cache_key = self._cache_key(
                    project_id,
                    identity,
                    generation_before,
                )

                cached_data = await self.redis.get(cache_key)

                generation_after = (
                    self._decode_response(await self.redis.get(version_key)) or "0"
                )
                generation = generation_after

                if generation_before != generation_after:
                    continue

                if cached_data is None:
                    return None, generation

                try:
                    payload = json.loads(cached_data)
                except json.JSONDecodeError, TypeError:
                    logger.warning(
                        "Invalid task cache payload for project %s",
                        project_id,
                    )
                    return None, generation

                if not isinstance(payload, dict):
                    logger.warning(
                        "Unexpected task cache payload for project %s",
                        project_id,
                    )
                    return None, generation

                return payload, generation

            return None, generation

        except (RedisError, TimeoutError, OSError) as exc:
            logger.warning(
                "Task cache read failed for project %s: %s",
                project_id,
                exc,
            )
            return None, None

    async def set(
        self,
        project_id: UUID,
        identity: dict[str, Any],
        generation: str | None,
        payload: dict[str, Any],
    ) -> None:
        if generation is None:
            return

        version_key = self._version_key(project_id)

        cache_key = self._cache_key(
            project_id,
            identity,
            generation,
        )

        try:
            current_generation = await self.redis.get(version_key) or "0"

            # Never cache a result under an obsolete generation.
            if current_generation != generation:
                return

            serialized = json.dumps(
                payload,
                separators=(",", ":"),
                default=str,
            )

            await self.redis.set(
                cache_key,
                serialized,
                ex=self.ttl_seconds,
            )

        except (RedisError, TimeoutError, OSError) as exc:
            logger.warning(
                "Task cache write failed for project %s: %s",
                project_id,
                exc,
            )

    async def invalidate_project(self, project_id: UUID) -> None:
        try:
            # Incrementing the generation invalidates all previous
            # cache entries without scanning or deleting individual keys.
            await self.redis.incr(self._version_key(project_id))

        except (RedisError, TimeoutError, OSError) as exc:
            logger.warning(
                "Task cache invalidation failed for project %s: %s",
                project_id,
                exc,
            )

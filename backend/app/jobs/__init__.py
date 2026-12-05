"""Background jobs: in-process asyncio worker + SQLite tables (job_tasks, job_events).

    manager = setup(app, database=db, pipeline=pipeline)   # in create_app
    job_id = await manager.enqueue("generate_chapter", payload, dedupe_key)
"""
from .config import JobsConfig
from .manager import JobContext, JobManager, PermanentError
from .router import router

__all__ = ["JobContext", "JobManager", "JobsConfig", "PermanentError", "setup"]


def setup(app, *, database, pipeline, config=None, library=None):
    """Attach the manager and routes to a FastAPI app. The caller starts/stops it in the lifespan."""
    from .handlers import make_generate_handler, make_section_handler

    manager = JobManager(database, config)
    manager.register("generate_chapter", make_generate_handler(database, pipeline, library))
    if library is not None:
        manager.register("generate_section", make_section_handler(library))
    app.state.jobs = manager
    app.include_router(router)
    return manager

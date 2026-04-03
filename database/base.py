from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, sessionmaker
import os
from dotenv import load_dotenv

load_dotenv(override=True)

# Database URL va sozlamalar
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///bot_database.db")

# MySQL uchun SSL va ulanish parametrlarini sozlash
connect_args = {}
if "mysql" in DATABASE_URL:
    # URL'dan ssl parametrini olib tashlab, connect_args orqali yuborish (aiomysql uchun)
    if "ssl=true" in DATABASE_URL.lower():
        import ssl
        DATABASE_URL = DATABASE_URL.replace("ssl=true", "").replace("SSL=true", "").rstrip("?&")
        # DigitalOcean managed DB SSL xatoligini oldini olish uchun
        ssl_ctx = ssl.create_default_context()
        ssl_ctx.check_hostname = False
        ssl_ctx.verify_mode = ssl.CERT_NONE
        connect_args["ssl"] = ssl_ctx

if "sqlite" in DATABASE_URL:
    if "timeout=" not in DATABASE_URL:
        if "?" in DATABASE_URL:
            DATABASE_URL += "&timeout=30"
        else:
            DATABASE_URL += "?timeout=30"

engine = create_async_engine(
    DATABASE_URL, 
    echo=False, 
    pool_pre_ping=True, 
    pool_recycle=3600,
    connect_args=connect_args
)
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

class Base(DeclarativeBase):
    pass

async def get_session() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        yield session

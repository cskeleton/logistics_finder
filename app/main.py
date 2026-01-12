from fastapi import FastAPI, UploadFile, File, HTTPException, Request, BackgroundTasks, Form, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
import pandas as pd
from typing import List, Optional
import os
from io import BytesIO
from datetime import date
from pathlib import Path
from dotenv import load_dotenv
from . import database
from .services import excel_service, price_service, statistics_service

# 加载 .env 文件
# 优先从项目根目录(/app/.env)加载（Docker 环境），如果不存在则从 app 目录加载（本地开发）
project_root = Path(__file__).resolve().parent.parent
env_file = project_root / ".env"
if not env_file.exists():
    env_file = Path(__file__).resolve().parent / ".env"
load_dotenv(env_file)

# 初始化数据库
database.init_db()

app = FastAPI(title="物流价格查询系统")

# 获取当前文件所在目录
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# 静态文件目录
STATIC_DIR = os.path.join(os.path.dirname(BASE_DIR), "static")

# 从环境变量获取上传密码
UPLOAD_PASSWORD = os.getenv("UPLOAD_PASSWORD", "default_password")

# 挂载静态文件
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=STATIC_DIR)

# 存储待处理的DataFrame
pending_dfs = {}

@app.post("/upload")
async def upload_excel(file: UploadFile = File(...), password: str = Form(...)):
    """上传Excel文件并处理数据"""
    try:
        # 验证密码
        if password != UPLOAD_PASSWORD:
            raise HTTPException(status_code=401, detail="密码错误")
        
        # 检查文件类型
        if not file.filename.endswith(('.xlsx', '.xls')):
            raise HTTPException(status_code=400, detail="只支持 .xlsx 或 .xls 格式的文件")
        
        # 读取Excel文件
        try:
            contents = await file.read()
            df = pd.read_excel(BytesIO(contents), skiprows=1)
            print(f"Excel文件读取成功，列名: {df.columns.tolist()}")
        except Exception as e:
            print(f"Excel文件读取失败: {str(e)}")
            raise HTTPException(status_code=400, detail=f"Excel文件读取失败: {str(e)}")
        finally:
            # 确保文件被关闭
            await file.close()
        
        # 检查必要的列是否存在
        required_columns = ['日期', '品名', '件数', '地址', '价格']
        missing_columns = [col for col in required_columns if col not in df.columns]
        if missing_columns:
            print(f"缺少必要的列: {missing_columns}")
            print(f"实际的列: {df.columns.tolist()}")
            raise HTTPException(status_code=400, detail=f"Excel文件格式不正确，缺少以下列：{', '.join(missing_columns)}")
        
        # 生成一个唯一的任务ID
        task_id = str(len(pending_dfs))
        # 存储DataFrame
        pending_dfs[task_id] = df
        
        return {"message": "文件已接收，开始解析数据", "task_id": task_id}
            
    except HTTPException:
        raise
    except Exception as e:
        print(f"服务器错误: {str(e)}")
        raise HTTPException(status_code=500, detail=f"服务器错误: {str(e)}")

@app.post("/parse/{task_id}")
async def parse_excel(task_id: str):
    """解析Excel数据"""
    try:
        if task_id not in pending_dfs:
            raise HTTPException(status_code=404, detail="未找到待处理的数据")
        
        df = pending_dfs[task_id]
        
        # 处理Excel数据
        try:
            await excel_service.process_excel(df)
            # 处理完成后删除数据
            del pending_dfs[task_id]
            return {"message": "数据添加成功"}
        except Exception as e:
            print(f"数据处理失败: {str(e)}")
            raise HTTPException(status_code=400, detail=f"数据处理失败: {str(e)}")
            
    except HTTPException:
        raise
    except Exception as e:
        print(f"服务器错误: {str(e)}")
        raise HTTPException(status_code=500, detail=f"服务器错误: {str(e)}")

@app.get("/search")
async def search(location: str, goods_type: Optional[str] = None):
    """查询物流价格"""
    try:
        return await price_service.search_prices(location, goods_type)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.get("/statistics", response_class=HTMLResponse)
async def statistics_page(request: Request):
    """统计页面"""
    return templates.TemplateResponse("statistics.html", {"request": request})

@app.get("/api/statistics/filters")
async def get_statistics_filters():
    """获取统计页面的筛选选项"""
    try:
        provinces = await statistics_service.get_available_provinces()
        goods_types = await statistics_service.get_available_goods_types()
        date_range = await statistics_service.get_date_range()
        return {
            "provinces": provinces,
            "goods_types": goods_types,
            "date_range": date_range
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/statistics/cities")
async def get_cities(province: str):
    """根据省份获取城市列表"""
    try:
        cities = await statistics_service.get_cities_by_province(province)
        return {"cities": cities}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/statistics/data")
async def get_statistics_data(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    province: Optional[str] = None,
    city: Optional[str] = None,
    goods_type: Optional[List[str]] = Query(None)
):
    """获取统计数据"""
    try:
        # 转换日期格式
        start = date.fromisoformat(start_date) if start_date else None
        end = date.fromisoformat(end_date) if end_date else None

        # 调试：输出接收到的参数
        print(f"接收到的货物类型参数: {goods_type}")

        data = await statistics_service.get_statistics(
            start_date=start,
            end_date=end,
            province=province if province else None,
            city=city if city else None,
            goods_type=goods_type if goods_type else None
        )
        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/", response_class=HTMLResponse)
async def read_root(request: Request):
    """返回主页"""
    return templates.TemplateResponse("index.html", {"request": request}) 
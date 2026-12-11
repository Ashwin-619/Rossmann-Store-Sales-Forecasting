from fastapi import FastAPI,Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from src.pipeline.data_pipeline import FeaturePipeline
from src.schema.input_data import InputFeatures, InsertData
from src.inference.predictor import TwoStageModelPipeline
from src.database.storing_data import save_inference_data
from src.database.inference_to_main import inference_to_main
import time

import os
import urllib.request

ARTIFACTS = {
    "DB/Sales_data.db": "https://github.com/Ashwin-619/Rossmann-Store-Sales-Forecasting/releases/download/v1.0.0/Sales_data.db",
    "models/sales_final_model.pkl": "https://github.com/Ashwin-619/Rossmann-Store-Sales-Forecasting/releases/download/v1.0.0/sales_final_model.pkl",
    "models/customer_final_model.pkl": "https://github.com/Ashwin-619/Rossmann-Store-Sales-Forecasting/releases/download/v1.0.0/customer_final_model.pkl",
    "models/categorical_schemas.pkl": "https://github.com/Ashwin-619/Rossmann-Store-Sales-Forecasting/releases/download/v1.0.0/categorical_schemas.pkl"
}

def download_missing_artifacts():
    for filepath, url in ARTIFACTS.items():
        if not os.path.exists(filepath):
            os.makedirs(os.path.dirname(filepath), exist_ok=True)
            print(f"Downloading {filepath} (first-time setup)...")
            urllib.request.urlretrieve(url, filepath)
            print(f"Saved {filepath}")

download_missing_artifacts()


app = FastAPI()

feature_pipeline = FeaturePipeline()

model_pipeline = TwoStageModelPipeline(
    customer_model_path=r"models\customer_final_model.pkl",
    sales_model_path=r"models\sales_final_model.pkl",
    customer_col_name="predicted_customers"  # Match column name used during training
)

@app.get('/')
def home():
    return {'message': 'Two-stage sales prediction service online.'}

@app.post('/predict')
def predict(data: InputFeatures):
    # Step A: Transform raw payload into 1-row feature DataFrame
    
    start_time = time.perf_counter()

    features_df = feature_pipeline.transform(data)

    # Step B: Run sequential inference (Customer Model -> Sales Model)
    results = model_pipeline.predict(features_df)

    # Step C: Save inference data
    save_inference_data(
        inference_data=features_df.to_dict(orient="records")[0],
        db_path=r"DB\Sales_data.db",
        predicted_customers=results['predicted_customers'],
        predicted_sales=results['predicted_sales'],
        date=data.Date.isoformat()
    )
    end_time = time.perf_counter()
    latency_ms = (end_time - start_time) * 1000
    # Step C: Return clean JSON payload
    return {
        "predictions_for_Sales": results['predicted_sales'],
        "predictions_for_Customers": results['predicted_customers'],
        "input" : features_df.to_dict(orient="records")[0], # Return the input features for reference
        "latency_ms": latency_ms  # Include latency in the response
    }

@app.post('/insert_data')
def insert_sales_data(data: InsertData):
    # Insert data into the database 
    data_dict = data.model_dump(mode="python")
    message=inference_to_main(data_dict)
    return message

@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(exc: StarletteHTTPException):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    content = {
        "detail": "Validation error",
        "errors": exc.errors(),
        "body": exc.body
    }
    return JSONResponse(status_code=422, content=content)

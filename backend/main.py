import time
import os
import json
import logging
import boto3
import pandas as pd
from datetime import datetime
from dotenv import load_dotenv
import extractor
import processor
import formatting as formatter

load_dotenv()

# Config
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - [PIPELINE] - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger("RealTimePipeline")

TARGET_BUCKET_NAME = os.getenv("TARGET_BUCKET_NAME", "")
TARGET_PREFIX = os.getenv("TARGET_PREFIX", "")
SQS_QUEUE_URL = os.getenv("SQS_QUEUE_URL", "")
AWS_REGION = os.getenv("AWS_REGION", "")

# Initial Batch Load (S3)
def process_existing_s3_files():
    """
    Scans the specified S3 bucket and processes all existing JSON files.
    This runs once at the startup to ensure historical data is loaded.
    """
    logger.info("="*60)
    logger.info(f"[BATCH] Starting Initial Load from S3 Bucket: {TARGET_BUCKET_NAME}")
    logger.info("="*60)

    s3 = boto3.client('s3', region_name=AWS_REGION)
    paginator = s3.get_paginator('list_objects_v2')
    
    total_files_scanned = 0
    processed_count = 0

    try:
        # Paginate through the bucket to handle large numbers of files
        pages = paginator.paginate(Bucket=TARGET_BUCKET_NAME, Prefix=TARGET_PREFIX)

        for page in pages:
            if 'Contents' not in page:
                continue
            
            for obj in page['Contents']:
                key = obj['Key']
                
                # Filter: Process only .json files
                if not key.lower().endswith('.json'):
                    continue
                
                total_files_scanned += 1
                
                try:
                    # Read file content directly from S3 (In-memory)
                    response = s3.get_object(Bucket=TARGET_BUCKET_NAME, Key=key)
                    file_content = response['Body'].read().decode('utf-8')
                    data = json.loads(file_content)

                    # Parse data using the extractor logic
                    new_rows = extractor.parse_microbiology(data, key)
                    
                    if new_rows:
                        # Append to Master CSV immediately
                        df = pd.DataFrame(new_rows)
                        header_mode = not os.path.exists(extractor.OUTPUT_FILE)
                        df.to_csv(extractor.OUTPUT_FILE, mode='a', header=header_mode, index=False)
                        processed_count += 1
                        
                except Exception as e:
                    logger.warning(f"[BATCH] Failed to process file {key}: {e}")
                
                # Log progress every 100 files
                if total_files_scanned % 100 == 0:
                    logger.info(f"   ... Scanned {total_files_scanned} files so far.")

        logger.info(f"[BATCH] Initial Load Complete.")
        logger.info(f"[BATCH] Processed {processed_count} valid JSON files out of {total_files_scanned} scanned.")
        
        # Update the report once after batch processing
        if processed_count > 0:
            run_full_pipeline_update()

    except Exception as e:
        logger.error(f"[BATCH] Critical Error during S3 Batch Processing: {e}")

# Report Pipeline Trigger
def run_full_pipeline_update():
    """
    Triggers the Processor (Statistics) and Formatter (Excel Styling)
    to regenerate the final Antibiogram report.
    """
    logger.info("[TRIGGER] Updating Antibiogram Excel report...")
    
    try:
        # Step 1: Run Processor
        logger.info("[STEP 1] Running Processor (Calculating Stats)...")
        processor.main()
        
        # Step 2: Run Formatter
        logger.info("[STEP 2] Running Formatter (Generating Excel)...")
        formatter.main()
        
        logger.info("[SUCCESS] Antibiogram Excel has been successfully updated.")
        
    except Exception as e:
        logger.error(f"[ERROR] Failed during reporting pipeline update: {e}")

# Real-time SQS Listener
def listen_and_process():
    """
    Continuously polls SQS for new file events.
    Downloads -> Parses -> Appends -> Updates Report.
    """
    try:
        sqs = boto3.client('sqs', region_name=AWS_REGION)
    except Exception as e:
        logger.critical(f"[ERROR] Failed to connect to AWS SQS: {e}")
        return

    logger.info("="*60)
    logger.info(f"[REAL-TIME] Switching to SQS Listening Mode.")
    logger.info(f"[INFO] Watching Queue: {SQS_QUEUE_URL}")
    logger.info("="*60)

    while True:
        try:
            # Long Polling (Wait up to 20 seconds for a message)
            response = sqs.receive_message(
                QueueUrl=SQS_QUEUE_URL,
                MaxNumberOfMessages=1,
                WaitTimeSeconds=20
            )

            if 'Messages' in response:
                for msg in response['Messages']:
                    logger.info("[EVENT] New SQS Message Received.")
                    
                    try:
                        body = json.loads(msg['Body'])
                        data_processed = False

                        # Handle SNS-wrapped SQS messages (SNS → SQS routing)
                        if body.get('Type') == 'Notification' and 'Message' in body:
                            body = json.loads(body['Message'])

                        bucket = body.get('bucket')
                        key = body.get('key')

                        if bucket and key:
                            try:
                                s3 = boto3.client('s3', region_name=AWS_REGION)
                                response = s3.get_object(Bucket=bucket, Key=key)
                                file_content = response['Body'].read().decode('utf-8')
                                data = json.loads(file_content)

                                new_rows = extractor.parse_microbiology(data, key)

                                if new_rows:
                                    df = pd.DataFrame(new_rows)
                                    header_mode = not os.path.exists(extractor.OUTPUT_FILE)
                                    df.to_csv(extractor.OUTPUT_FILE, mode='a', header=header_mode, index=False)

                                    logger.info(f"[DATA] Appended {len(new_rows)} rows to Master CSV.")
                                    data_processed = True
                                else:
                                    logger.warning("[WARNING] File parsed but contained no valid data.")
                            except Exception as s3_e:
                                logger.warning(f"[SQS] Failed to read s3://{bucket}/{key}: {s3_e}")

                        # Delete message from queue
                        sqs.delete_message(QueueUrl=SQS_QUEUE_URL, ReceiptHandle=msg['ReceiptHandle'])
                        logger.info("[INFO] Message processed and deleted from SQS.")

                        # Trigger Report Update if data was added
                        if data_processed:
                            run_full_pipeline_update()
                        else:
                            logger.info("[INFO] No valid data found. Skipping report update.")

                    except Exception as inner_e:
                        logger.error(f"[ERROR] Failed to process message: {inner_e}")

            else:
                # Heartbeat (Optional)
                print(".", end="", flush=True)

        except KeyboardInterrupt:
            logger.info("\n[STOP] Pipeline stopped by user.")
            break
        except Exception as e:
            logger.error(f"\n[ERROR] System Error in polling loop: {e}")
            time.sleep(5)

# Main Execution
if __name__ == "__main__":
    extractor.load_location_mapping()

    # Step 1: Process Historical Data (Batch)
    # Comment out the next line if you don't want to re-scan S3 every time.
    process_existing_s3_files()

    # Step 2: Start Real-time Monitoring
    listen_and_process()
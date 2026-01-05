import argparse
import os
import re
import shutil
import sys
import time
from google.cloud import storage

from google import genai
from google.genai import types
from google.genai.types import HttpOptions
import subprocess

# ---------------- 설정 부분 ----------------
# 1. Google Cloud Gen AI 초기화
# Google Cloud CLI가 인증되어 있고, 프로젝트가 설정되었다고 가정합니다.
# `gcloud auth application-default login`
# `gcloud config set project gemini-code-assist-448014`
# 코드를 실행하기 전에 위 명령어를 터미널에서 실행해주세요.

os.environ["GOOGLE_CLOUD_PROJECT"] = "gemini-code-assist-448014"  # 여기에 실제 프로젝트 ID를 입력하세요.
os.environ["GOOGLE_CLOUD_LOCATION"] = "global"
os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "True"

try:
    client = genai.Client(http_options=HttpOptions(api_version="v1"))
except Exception as e:
    print(f"Google Cloud GenAI 초기화 실패: {e}")
    print("Google Cloud 프로젝트 설정 및 인증을 확인하세요.")
    exit()


# 2. GCS 버킷 설정
BUCKET_NAME = "books-9c2c1ad1"
#SOURCE_PREFIX = "adorno/"
#SOURCE_PREFIX = "product_management/"
#SOURCE_PREFIX = "dc4/"
SOURCE_PREFIX = "caphi/"
FILE_PATTERN = r"\.pdf$"

# 3. 로컬 저장 경로
LOCAL_SAVE_DIR = SOURCE_PREFIX # "./gemini_extracted_texts"

# 4. 사용할 모델 (Vertex AI에서 지원하는 모델 이름으로 변경됨)
MODEL_NAME = "gemini-3-pro-preview"

# -------------------------------------------

def list_target_blobs(bucket_name, prefix, pattern):
    """GCS에서 대상 파일 목록을 가져옵니다."""
    storage_client = storage.Client()
    blobs = storage_client.list_blobs(bucket_name, prefix=prefix)
    
    target_files = []
    for blob in blobs:
#        if re.match(pattern, os.path.basename(blob.name)):
        if blob.name.endswith("pdf"):
            target_files.append(blob)
    print(f"target_files: {target_files}")
    return target_files

def process_pdf_with_gemini(blob, local_save_path):
    """
    Google Gen AI Gemini를 사용하여 GCS에 저장된 PDF를 직접 분석하고 텍스트를 추출합니다.
    """
    try:
        gcs_uri = f"gs://{blob.bucket.name}/{blob.name}"
        print(f"Processing {gcs_uri} with Google Gen AI...")

        # GCS URI로부터 직접 Part 생성 (MIME 타입 지정)
        pdf_file = types.Part(
            file_data=types.FileData(
                file_uri=gcs_uri,
                mime_type="application/pdf",
            )
        )

        # 프롬프트 작성
        prompt = """
        각 PDF 파일은 책의 한 챕터입니다. 
        이 파일의 모든 텍스트를 추출하여 깔끔한 마크다운(Markdown) 형식으로 변환해주세요.
        
        텍스트에 대해서는 다음 지침을 엄격히 따라주세요:
        1. **제목과 소제목**: 문맥을 파악하여 # (H1), ## (H2), ### (H3) 등을 사용해 구조화하세요.
        2. **본문**: 문단이 끊기지 않도록 자연스럽게 연결하고, 페이지 번호나 머리말(Running header)은 텍스트 흐름을 방해하지 않도록 제외하세요.
        3. **각주**: 책에 포함된 각주가 있다면 본문 해당 위치 근처나 챕터 끝에 잘 정리해서 포함하세요.
        4. **그대로 전사**: 내용을 요약하지 말고, 책에 있는 내용을 빠짐없이 그대로 전사(Transcribe)하세요.
        5. **언어**: 원문이 한국어라면 한국어로 정확하게 출력하세요. 원문이 한국어가 아니라면 한국어로 번역해서 출력하세요. 
        """
    #    6. **그림**: 그림이나 사진이 있다면 캡처하여 결과물인 markdown 문서에 base64로 인코드하여 포함시켜 주세요.

        # 텍스트 생성 요청 (타임아웃은 Vertex AI 클라이언트 기본 설정 사용)
        response = client.models.generate_content(
            model=MODEL_NAME, # "gemini-3-pro-preview",
            contents=[
                pdf_file,
                prompt, #"When does the image appear in the video? What is the context?",
            ],
        )
            # 결과 저장
        with open(local_save_path, "w", encoding="utf-8") as f:
            f.write(response.text)
        
        print(f"✅ Saved formatted text to: {local_save_path}")

    except Exception as e:
        print(f"❌ Error processing {blob.name}: {e}")

def split_pdf_by_chapter(pdf_path, output_dir, first_chapter=1, last_chapter=13):
    """
    Split a PDF into per-chapter PDFs using level-1 bookmarks.
    Keeps chapters in [first_chapter, last_chapter] and excludes front/back matter.
    Requires `pdftk` available on PATH.
    """
    if shutil.which("pdftk") is None:
        print("❌ pdftk not found. Please install pdftk and try again.")
        print("   macOS (brew): brew install pdftk-java")
        sys.exit(1)

    output_dir = os.path.abspath(output_dir)
    os.makedirs(output_dir, exist_ok=True)

    dump = subprocess.check_output(["pdftk", pdf_path, "dump_data"]).decode("utf-8", "ignore")

    entries = []
    cur_title = None
    cur_level = None
    for line in dump.splitlines():
        if line.startswith("BookmarkTitle: "):
            cur_title = line.split(": ", 1)[1]
        elif line.startswith("BookmarkLevel: "):
            cur_level = int(line.split(": ", 1)[1])
        elif line.startswith("BookmarkPageNumber: "):
            page = int(line.split(": ", 1)[1])
            if cur_title is not None:
                entries.append((cur_level, cur_title, page))
            cur_title = None
            cur_level = None

    # Chapter start pages from level-1 bookmarks
    def parse_chapter(title):
        patterns = [
            r"^Chapter\s+(\d+)\.\s*(.*)",
            r"^(\d+)\s*[\.\-:]\s*(.*)",
            r"^(\d+)\s+(.*)",
            r"^(\d+)(\D.*)",
            r"^(\d+)$",
        ]
        for pattern in patterns:
            m = re.match(pattern, title)
            if m:
                num = int(m.group(1))
                chapter_title = m.group(2).strip() if m.lastindex and m.lastindex >= 2 else ""
                if chapter_title:
                    return num, chapter_title
                return num, None
        return None

    chapters = []
    level1_entries = [(title, page) for level, title, page in entries if level == 1]
    i = 0
    while i < len(level1_entries):
        title, page = level1_entries[i]
        parsed = parse_chapter(title)
        if parsed:
            num, chapter_title = parsed
            if chapter_title is None:
                if i + 1 < len(level1_entries):
                    next_title, next_page = level1_entries[i + 1]
                    if next_page == page:
                        chapter_title = next_title.strip()
                        i += 1
            if chapter_title:
                print(title)
                chapters.append((num, chapter_title, page))
        i += 1

    # Determine the end page by the next level-1 bookmark
    level1_sorted = sorted(level1_entries, key=lambda x: x[1])
    next_page = {page: None for _, page in level1_sorted}
    for i, (_, page) in enumerate(level1_sorted):
        if i + 1 < len(level1_sorted):
            next_page[page] = level1_sorted[i + 1][1]

    for num, title, start in chapters:
        if not (first_chapter <= num <= last_chapter):
            continue
        end = next_page.get(start)
        if end is None:
            continue
        end_page = end - 1
        out_path = os.path.join(output_dir, f"chapter_{num:02d}.pdf")
        subprocess.check_call(["pdftk", pdf_path, "cat", f"{start}-{end_page}", "output", out_path])
        print(f"✅ Saved {out_path} ({start}-{end_page})")

def main():
    parser = argparse.ArgumentParser(description="Extract chapter PDFs or process PDFs with Gemini.")
    parser.add_argument("--split-pdf", help="Path to a PDF to split into chapters.")
    parser.add_argument("--output-dir", default="dbre/chapters", help="Output directory for chapter PDFs.")
    parser.add_argument("--first-chapter", type=int, default=1, help="First chapter number to extract.")
    parser.add_argument("--last-chapter", type=int, default=13, help="Last chapter number to extract.")
    args = parser.parse_args()

    if args.split_pdf:
        split_pdf_by_chapter(
            pdf_path=args.split_pdf,
            output_dir=args.output_dir,
            first_chapter=args.first_chapter,
            last_chapter=args.last_chapter,
        )
        return

    if not os.path.exists(LOCAL_SAVE_DIR):
        os.makedirs(LOCAL_SAVE_DIR)

    target_blobs = list_target_blobs(BUCKET_NAME, SOURCE_PREFIX, FILE_PATTERN)
    print(f"Found {len(target_blobs)} PDF files to process.")

    for blob in target_blobs:
        filename = os.path.basename(blob.name)
        filename_no_ext = os.path.splitext(filename)[0]
        save_path = os.path.join(LOCAL_SAVE_DIR, f"{filename_no_ext}.md")
        
        process_pdf_with_gemini(blob, save_path)
        
        # API 호출 제한(Rate Limit)을 피하기 위해 파일 간 약간의 대기 시간 추가
        time.sleep(60)

if __name__ == "__main__":
    main()

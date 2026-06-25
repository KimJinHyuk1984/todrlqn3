import os
import streamlit as st
import pandas as pd
import openai
import time
import io


st.set_page_config(page_title="생기부 바이트 맞춤기", layout="wide")

# --- CSS: 코드 블록 자동 줄바꿈 & 스타일 설정 ---
def inject_custom_css():
    st.markdown(
        """
        <style>
        code {
            white-space: pre-wrap !important;
            word-break: break-word !important;
        }
        .stCode {
            font-size: 16px !important;
            line-height: 1.6 !important;
        }
        </style>
        """,
        unsafe_allow_html=True
    )

# --- 1. 바이트 계산 로직 (NEIS 기준) ---
def calculate_custom_bytes(text):
    if not isinstance(text, str):
        return 0

    total_bytes = 0
    for char in text:
        if ord('가') <= ord(char) <= ord('힣'):
            if (ord(char) - 0xAC00) % 28 > 0:
                total_bytes += 3  # 받침 O
            else:
                total_bytes += 2  # 받침 X
        else:
            total_bytes += 2  # 영어, 공백, 특수문자

    return total_bytes

# --- 2. GPT 요약 함수 ---
def reduce_text_length(text, target_byte, current_byte, api_key, attempt=1):
    client = openai.OpenAI(api_key=api_key)
    approx_chars = int(target_byte / 2.5)

    instruction = "내용을 유지하되 문장을 간결하게 다듬으세요."
    if attempt > 1:
        instruction = "아직 내용이 깁니다. 불필요한 수식어를 과감히 삭제하고 핵심만 남기세요."

    prompt = f"""
    **Instructions**:
    - 당신은 학교생활기록부 입력 전문가입니다.
    - 현재 텍스트는 {current_byte} 바이트입니다. 이를 {target_byte} 바이트 미만으로 줄여야 합니다.
    - {instruction}
    - 문체는 '~함', '~음', '~임' 등의 명사형 종결어미를 유지하세요.
    - 목표 길이는 한글 기준 약 {approx_chars}자 이내입니다.

    **Current Text**:
    {text}
    """

    try:
        response = client.chat.completions.create(
            model="gpt-5.2",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3
        )
        return response.choices[0].message.content
    except Exception as e:
        return f"Error: {e}"

# --- 3. 메인 함수 ---
def main():
    inject_custom_css()

    st.sidebar.title("설정")

    # ✅ .env에서 기본 API 키 로드
    env_api_key = os.getenv("OPENAI_API_KEY", "").strip()

    # ✅ (옵션) env에 없을 때만 입력 받기
    if env_api_key:
        api_key = env_api_key
        st.sidebar.success("✅ OPENAI_API_KEY가 .env(환경변수)에서 로드됨")
        # 굳이 입력창 안 띄우고 싶으면 아래 라인 주석 유지
        st.sidebar.text_input("OpenAI API 키(.env 사용 중)", value="********", disabled=True)
    else:
        st.sidebar.warning("⚠️ .env에 OPENAI_API_KEY가 없어 입력이 필요함")
        api_key = st.sidebar.text_input("OpenAI API 키", type="password")

    st.title("⚡ 생기부 바이트 맞춤 (즉시 보기 모드)")
    st.markdown("작업이 완료되는 즉시 결과가 표시됩니다. 우측 상단 아이콘(📄)을 눌러 복사하세요.")

    uploaded_file = st.file_uploader("엑셀/CSV 파일을 업로드하세요", type=["xlsx", "csv"])

    if uploaded_file:
        if uploaded_file.name.endswith('.csv'):
            df = pd.read_csv(uploaded_file)
        else:
            df = pd.read_excel(uploaded_file)

        text_cols = df.select_dtypes(include=['object']).columns.tolist()
        if not text_cols:
            st.error("문자열 데이터가 없습니다.")
            return

        target_col = st.selectbox("작업할 열(Column) 선택", text_cols, index=len(text_cols)-1)

        df['현재_바이트'] = df[target_col].apply(calculate_custom_bytes)

        st.write("---")
        col1, col2 = st.columns(2)
        with col1:
            limit_byte = st.number_input("목표 바이트(Byte)", value=1500, step=100)
        with col2:
            over_count = len(df[df['현재_바이트'] > limit_byte])
            st.metric("초과 인원", f"{over_count}명 / {len(df)}명")

        if st.button("🚀 작업 시작"):
            if not api_key:
                st.error("API 키를 입력하거나 .env에 OPENAI_API_KEY를 설정해주세요.")
                return

            status_box = st.empty()
            progress_bar = st.progress(0)

            st.write("### 📝 처리 결과(글 상자 오른쪽 상단으로 마우스를 옮기면 복사버튼이 활성화 됩니다.)")

            new_df = df.copy()
            total_rows = len(new_df)
            max_retries = 3

            for i, row in new_df.iterrows():
                current_text = row[target_col]
                current_b = calculate_custom_bytes(current_text)
                student_name = row[new_df.columns[0]]

                status_box.info(f"🔄 [{i+1}/{total_rows}] **{student_name}** 학생 처리 중...")

                if current_b > limit_byte:
                    retry_count = 0
                    while retry_count < max_retries:
                        retry_count += 1
                        reduced_text = reduce_text_length(current_text, limit_byte, current_b, api_key, retry_count)

                        if "Error" in reduced_text:
                            st.error(f"{student_name} 에러: {reduced_text}")
                            break

                        current_text = reduced_text
                        current_b = calculate_custom_bytes(current_text)

                        if current_b <= limit_byte:
                            break
                        time.sleep(0.2)

                    new_df.at[i, target_col] = current_text

                if current_b > limit_byte:
                    status_emoji = "⚠️ 초과"
                    status_color = "red"
                else:
                    status_emoji = "✅ 완료"
                    status_color = "blue"

                with st.container():
                    st.markdown(
                        f"#### {student_name} | <span style='color:{status_color}'>{current_b} Byte</span> {status_emoji}",
                        unsafe_allow_html=True
                    )
                    st.code(current_text, language="text")
                    st.divider()

                progress_bar.progress((i + 1) / total_rows)
                time.sleep(0.1)

            status_box.success("작업 완료! 엑셀 파일도 다운로드 가능합니다.")

            output = io.BytesIO()
            with pd.ExcelWriter(output) as writer:
                new_df.to_excel(writer, index=False)

            st.download_button(
                label="📥 최종 결과 엑셀 다운로드",
                data=output.getvalue(),
                file_name=f"바이트작업완료_{limit_byte}B.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )

if __name__ == "__main__":
    main()
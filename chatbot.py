import json
import os
from datetime import datetime
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()

# Configure the Gemini API key
# Make sure to set your GOOGLE_API_KEY in a .env file
gemini_api_key = os.getenv("GEMINI_API_KEY")
if not gemini_api_key:
    raise ValueError("GEMINI_API_KEY not found. Please set it in your .env file.")
genai.configure(api_key=gemini_api_key)

# Constants
STATE_FILE = 'final/state.json'
QUESTION_BANK_FILE = 'final/question_bank.json'

def load_json(file_path):
    """Loads a JSON file."""
    with open(file_path, 'r', encoding='utf-8') as f:
        return json.load(f)

def save_json(data, file_path):
    """Saves data to a JSON file."""
    with open(file_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

def get_current_question(state, question_bank):
    """Gets the current question based on the state."""
    test_type = state['test_type']
    current_index = state['current_index']
    questions = sorted(question_bank[test_type], key=lambda q: q['order'])
    
    if 0 <= current_index < len(questions):
        return questions[current_index]
    return None

def ask_question(question):
    """Prints the question in a user-friendly format."""
    if not question:
        return
    
    print("\n" + "="*50)
    print(f"Câu hỏi {question['order']}:")
    print(question['text'])
    print("\n" + "-"*50)
    print("Vui lòng trả lời bằng một trong các lựa chọn sau:")
    print("0 = Không ngày nào")
    print("1 = Vài ngày")
    print("2 = Hơn nửa số ngày")
    print("3 = Gần như mỗi ngày")
    print("="*50)
    return input("Câu trả lời của bạn: ")

def validate_answer(question, user_answer):
    """Validates the user's answer using the Gemini API."""
    model = genai.GenerativeModel('gemini-2.5-flash')
    
    system_prompt = """
    Bạn là bộ máy chuẩn hoá câu trả lời cho thang PHQ.
    Nhiệm vụ: từ câu hỏi và câu trả lời tự do của người dùng, suy ra điểm 0-3 theo mô tả:
    0=Không ngày nào, 1=Vài ngày, 2=Hơn nửa số ngày, 3=Gần như mỗi ngày.
    Chỉ trả JSON với khóa: score (0|1|2|3|null), valid (bool), reason (string, optional), red_flag (bool, optional).
    "red_flag" = true nếu có ý nghĩ tự hại, chết, nguy cơ an toàn cao.
    Không thêm văn bản ngoài JSON.
    """
    
    user_prompt = f"""
    question: "{question['text']}"
    user_answer: "{user_answer}"
    return_schema:
    {{
      "score": 0|1|2|3|null,
      "valid": true|false,
      "reason": "string (nêu ngắn gọn vì sao không hợp lệ, hoặc 'ok')",
      "red_flag": true|false
    }}
    """

    try:
        response = model.generate_content(
            user_prompt,
            generation_config=genai.types.GenerationConfig(
                candidate_count=1,
                temperature=0.1,
                response_mime_type="application/json"
            )
        )
        # Clean up the response to ensure it's valid JSON
        cleaned_response = response.text.strip().replace("```json", "").replace("```", "").strip()
        return json.loads(cleaned_response)
    except Exception as e:
        print(f"Error calling Gemini API: {e}")
        return {"valid": False, "reason": "Lỗi hệ thống khi xử lý câu trả lời."}

def score_phq4(answers):
    """Calculates the score for the PHQ-4 test."""
    total = sum(answers.values())
    gad2 = answers.get('phq4_q1', 0) + answers.get('phq4_q2', 0)
    phq2 = answers.get('phq4_q3', 0) + answers.get('phq4_q4', 0)

    if 0 <= total <= 2:
        level = "Bình thường"
    elif 3 <= total <= 5:
        level = "Nhẹ"
    elif 6 <= total <= 8:
        level = "Trung bình"
    else:
        level = "Nặng"
        
    return {
        "total": total,
        "level": level,
        "subscores": {"gad2": gad2, "phq2": phq2}
    }

def score_phq9(answers):
    """Calculates the score for the PHQ-9 test."""
    total = sum(answers.values())
    
    if 0 <= total <= 4:
        level = "Không/Ít triệu chứng"
    elif 5 <= total <= 9:
        level = "Nhẹ"
    elif 10 <= total <= 14:
        level = "Trung bình"
    elif 15 <= total <= 19:
        level = "Trung bình - Nặng"
    else:
        level = "Nặng"
        
    return {
        "total": total,
        "level": level,
        "subscores": None
    }

def run_chatbot():
    """Main function to run the chatbot."""
    state = load_json(STATE_FILE)
    question_bank = load_json(QUESTION_BANK_FILE)

    while not state.get('completed', False):
        question = get_current_question(state, question_bank)

        if not question:
            # All questions answered, now score the test
            print("\nCảm ơn bạn đã hoàn thành bài khảo sát. Đang xử lý kết quả...")
            
            test_type = state['test_type']
            if test_type == "PHQ4":
                result = score_phq4(state['answers'])
            elif test_type == "PHQ9":
                result = score_phq9(state['answers'])
            else:
                print(f"Lỗi: Loại test không hợp lệ '{test_type}'.")
                break

            state['result'] = {
                **result,
                "completed_at": datetime.now().isoformat()
            }
            state['completed'] = True
            save_json(state, STATE_FILE)
            
            print("\n" + "="*10 + " KẾT QUẢ " + "="*10)
            print(f"Điểm tổng: {result['total']}")
            print(f"Mức độ: {result['level']}")
            if result.get('subscores'):
                print(f"Điểm thành phần: GAD-2: {result['subscores']['gad2']}, PHQ-2: {result['subscores']['phq2']}")
            print("="*28)
            print("\nLưu ý: Kết quả này chỉ mang tính tham khảo và không thay thế chẩn đoán y tế chuyên nghiệp.")
            break

        # ASKING state
        user_answer = ask_question(question)
        
        # VALIDATING state
        validation = validate_answer(question, user_answer)
        
        if validation.get('valid'):
            # ADVANCING state
            score = validation['score']
            state['answers'][question['id']] = score
            state['current_index'] += 1
            save_json(state, STATE_FILE)
            print(f"Đã ghi nhận câu trả lời của bạn (Điểm: {score}).")

            if validation.get('red_flag'):
                print("\n" + "!"*50)
                print("CẢNH BÁO AN TOÀN:")
                print("Chúng tôi nhận thấy có dấu hiệu về ý định tự hại trong câu trả lời của bạn.")
                print("Nếu bạn đang gặp khủng hoảng, vui lòng liên hệ ngay với chuyên gia tâm lý hoặc đường dây nóng hỗ trợ.")
                print("!"*50)
        else:
            # REASKING state
            reason = validation.get('reason', 'Câu trả lời không hợp lệ.')
            print(f"\nLỗi: {reason}")
            print("Vui lòng thử lại. Hãy chọn một số từ 0 đến 3 hoặc mô tả ngắn gọn hơn.")

if __name__ == "__main__":
    run_chatbot()


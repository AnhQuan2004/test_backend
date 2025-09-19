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

def run_structured_assessment():
    """Run the structured assessment with direct questions."""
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
        user_answer = input("Câu trả lời của bạn: ")
        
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
                print("Nếu bạn đang gặp khủng hoảng, vui lòng liên hệ ngay với chuyên gia tâm lý hoặc đường dây nóng hỗ trợ:")
                print("* Đường dây nóng Sức khỏe Tâm thần & Hỗ trợ Xã hội: 1900636446")
                print("* Đường dây nóng Tư vấn Tâm lý Miễn phí 24/7 (VPBX): 19006184 hoặc 19006186")
                print("!"*50)
        else:
            # REASKING state
            reason = validation.get('reason', 'Câu trả lời không hợp lệ.')
            print(f"\nLỗi: {reason}")
            print("Vui lòng thử lại. Hãy chọn một số từ 0 đến 3 hoặc mô tả ngắn gọn hơn.")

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

def run_aura_conversation():
    """Run the conversational assessment with Aura."""
    model = genai.GenerativeModel('gemini-2.5-flash')
    state = load_json(STATE_FILE)
    question_bank = load_json(QUESTION_BANK_FILE)
    
    # Get PHQ4 questions
    phq4_questions = sorted(question_bank["PHQ4"], key=lambda q: q['order'])
    
    # Initialize conversation state
    current_question_idx = 0
    current_question = phq4_questions[current_question_idx]
    current_scores = {}
    validated = False
    safety_flag = False
    
    # Welcome message
    print("\n" + "="*50)
    print("Xin chào, tôi là Aura. Cảm ơn bạn đã tin tưởng và đến đây.")
    print("Tôi sẽ hỏi bạn một vài câu hỏi về cảm xúc của bạn trong hai tuần qua.")
    print("="*50)
    
    # Start assessment loop
    while current_question_idx < len(phq4_questions) and not safety_flag:
        # Get current question
        current_question = phq4_questions[current_question_idx]
        question_id = current_question['id']
        
        if not validated:
            # Ask question with scale
            print(f"\nQ{current_question_idx+1}/{len(phq4_questions)} - {current_question['text']}")
            print("Chọn 0,1,2,3: 0=Không ngày nào; 1=Vài ngày; 2=Hơn nửa số ngày; 3=Gần như mỗi ngày.")
            user_answer = input("Câu trả lời của bạn: ")
            
            # Check for safety concerns
            if any(keyword in user_answer.lower() for keyword in [
                "tự tử", "chết", "muốn chết", "mệt mỏi sống", "kết thúc tất cả", 
                "không muốn sống", "cái chết", "chỉ muốn chết", "không chịu nổi nữa"
            ]):
                safety_flag = True
                print("\n" + "!"*50)
                print("CẢNH BÁO AN TOÀN:")
                print("Chúng tôi nhận thấy có dấu hiệu về ý định tự hại trong câu trả lời của bạn.")
                print("Nếu bạn đang gặp khủng hoảng, vui lòng liên hệ ngay với chuyên gia tâm lý hoặc đường dây nóng hỗ trợ:")
                print("* Đường dây nóng Sức khỏe Tâm thần & Hỗ trợ Xã hội: 1900636446")
                print("* Đường dây nóng Tư vấn Tâm lý Miễn phí 24/7 (VPBX): 19006184 hoặc 19006186")
                print("!"*50)
                break
            
            # Process answer
            score = None
            
            # Direct mapping if user entered a number
            if user_answer in ["0", "1", "2", "3"]:
                score = int(user_answer)
                validated = True
            # Text-based mapping
            elif any(term in user_answer.lower() for term in ["không ngày nào", "không bao giờ", "không hề"]):
                score = 0
                validated = True
            elif any(term in user_answer.lower() for term in ["vài ngày", "thỉnh thoảng", "đôi khi"]):
                score = 1
                validated = True
            elif any(term in user_answer.lower() for term in ["nửa số ngày", "thường xuyên", "nhiều ngày"]):
                score = 2
                validated = True
            elif any(term in user_answer.lower() for term in ["mỗi ngày", "liên tục", "hầu như ngày nào"]):
                score = 3
                validated = True
            else:
                # Need to ask again for a valid response
                print("\nĐể chấm theo thang, bạn chọn giúp 0/1/2/3 nhé (0=Không ngày nào; 1=Vài ngày; 2=Hơn nửa số ngày; 3=Gần như mỗi ngày).")
                continue
            
            # Confirm the score with the user
            score_text = ["Không ngày nào", "Vài ngày", "Hơn nửa số ngày", "Gần như mỗi ngày"][score]
            print(f"\nMình ghi Q{current_question_idx+1} = {score} ({score_text}). Đúng chứ?")
            confirmation = input("(đúng/sai): ").lower()
            
            if confirmation in ["đúng", "dung", "d", "y", "yes", "ok", "đồng ý", "chính xác"]:
                # Save the score and move to next question
                current_scores[question_id] = score
                
                # Add a short empathetic response based on the score
                if score >= 2:
                    print("\nCảm ơn bạn đã chia sẻ. Tôi hiểu điều đó có thể khó khăn.")
                else:
                    print("\nCảm ơn bạn đã chia sẻ.")
                
                # Move to next question
                current_question_idx += 1
                validated = False
            else:
                # Ask the same question again
                print("\nVậy hãy cho tôi biết lại câu trả lời của bạn.")
                validated = False
    
    # Calculate and display results if assessment was completed
    if current_question_idx == len(phq4_questions) and not safety_flag:
        # Calculate scores
        total_score = sum(current_scores.values())
        gad2 = current_scores.get('phq4_q1', 0) + current_scores.get('phq4_q2', 0)
        phq2 = current_scores.get('phq4_q3', 0) + current_scores.get('phq4_q4', 0)
        
        # Determine level
        if 0 <= total_score <= 2:
            level = "Bình thường"
        elif 3 <= total_score <= 5:
            level = "Nhẹ"
        elif 6 <= total_score <= 8:
            level = "Trung bình"
        else:
            level = "Nặng"
        
        # Save results to state
        state['test_type'] = "PHQ4"
        state['answers'] = current_scores
        state['completed'] = True
        state['result'] = {
            "total": total_score,
            "level": level,
            "subscores": {"gad2": gad2, "phq2": phq2},
            "completed_at": datetime.now().isoformat()
        }
        save_json(state, STATE_FILE)
        
        # Display results
        print("\n" + "="*10 + " KẾT QUẢ " + "="*10)
        print(f"Điểm tổng PHQ-4: {total_score}")
        print(f"Mức độ: {level}")
        print(f"Điểm thành phần: GAD-2: {gad2}, PHQ-2: {phq2}")
        print("="*28)
        
        # Provide interpretation
        print("\nKết quả chi tiết:")
        print(f"- GAD-2 (lo âu): {gad2}/6 điểm")
        print(f"- PHQ-2 (trầm cảm): {phq2}/6 điểm")
        print(f"- Tổng PHQ-4: {total_score}/12 điểm")
        
        # Provide recommendations based on level
        print("\nDựa trên kết quả:")
        if level == "Bình thường":
            print("Bạn có vẻ đang có trạng thái tâm lý ổn định. Hãy tiếp tục duy trì các thói quen tốt và chăm sóc sức khỏe tinh thần của mình.")
        elif level == "Nhẹ":
            print("Bạn có thể đang trải qua một số khó khăn nhẹ về tâm lý. Hãy chú ý đến sức khỏe tinh thần và tìm kiếm sự hỗ trợ nếu các triệu chứng kéo dài.")
        elif level == "Trung bình":
            print("Kết quả cho thấy bạn có thể đang gặp khó khăn đáng kể về tâm lý. Việc tham khảo ý kiến chuyên gia tâm lý có thể giúp ích cho bạn.")
        else:
            print("Kết quả cho thấy bạn đang gặp nhiều khó khăn về tâm lý. Chúng tôi khuyến nghị bạn nên tìm kiếm sự hỗ trợ từ chuyên gia tâm lý càng sớm càng tốt.")
        
        print("\nLưu ý: Kết quả này chỉ mang tính tham khảo và không thay thế chẩn đoán y tế chuyên nghiệp.")

def main():
    """Main function to run the chatbot."""
    print("\n" + "="*50)
    print("CHƯƠNG TRÌNH ĐÁNH GIÁ SỨC KHỎE TÂM THẦN")
    print("="*50)
    print("Chọn chế độ đánh giá:")
    print("1. Đánh giá cấu trúc (câu hỏi trực tiếp)")
    print("2. Đánh giá qua trò chuyện với Aura")
    print("="*50)
    
    choice = input("Lựa chọn của bạn (1/2): ")
    
    # Reset state
    state = {
        "test_type": "PHQ4",
        "current_index": 0,
        "answers": {},
        "completed": False,
        "meta": {
            "locale": "vi-VN",
            "started_at": datetime.now().isoformat()
        }
    }
    save_json(state, STATE_FILE)
    
    if choice == "1":
        run_structured_assessment()
    elif choice == "2":
        run_aura_conversation()
    else:
        print("Lựa chọn không hợp lệ. Vui lòng chọn 1 hoặc 2.")

if __name__ == "__main__":
    main()
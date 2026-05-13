import pdfplumber
from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity

model = SentenceTransformer("all-MiniLM-L6-v2")


def extract_text_from_pdf(path):

    text = ""

    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            text += page.extract_text() + "\n"

    return text


def evaluate_pdf_answers(question_pdf, answer_pdf, max_marks=100):

    question_text = extract_text_from_pdf(question_pdf)
    student_text = extract_text_from_pdf(answer_pdf)

    embeddings = model.encode([
        question_text,
        student_text
    ])

    similarity = cosine_similarity(
        [embeddings[0]],
        [embeddings[1]]
    )[0][0]

    marks = round(similarity * max_marks, 2)

    return marks, similarity
from sentence_transformers import SentenceTransformer
from sklearn.metrics.pairwise import cosine_similarity

# Load AI model
model = SentenceTransformer("all-MiniLM-L6-v2")

def evaluate_answer(question, student_answer, reference_answer, max_marks=10):

    if not student_answer:
        return 0

    texts = [
        question + " " + reference_answer,
        student_answer
    ]

    embeddings = model.encode(texts)

    similarity = cosine_similarity(
        [embeddings[0]],
        [embeddings[1]]
    )[0][0]

    marks = round(similarity * max_marks, 2)

    return marks
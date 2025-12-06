from app.pdf_classifier import classify_text


def test_classifier_tamil_weather():
    text = ""
    அறிக்கை இல : 36 TCW/25/12/03/01
    நிறம் : ஆம்பர்
    தாழமுக்ைம் ததாடர்பான ஆலலாசகன (“Ditwah” தித்வா என்ற புயலின் எச்சம்):
    இயற்கை அனர்த்தம் ததாடர்பான முன்தனச்சாிக்கை நிகலயத்தினால்,
    2025 டிசம்பர் 03 ஆம் திைதி அதிைாகல 04.30 மணி மணியில் தவளியிடப்பட்டது.
    ""
    result = classify_text(text)
    assert result.category == "weather"
    assert result.counts["weather"] >= 1

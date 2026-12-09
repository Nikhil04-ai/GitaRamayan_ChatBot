"""Study notes keyed to the passages needed to substantiate each answer."""

import re
from dataclasses import dataclass

from services.topic_passages import RAMAYANA_EPISODE_REASON


@dataclass(frozen=True)
class StudyNote:
    intent: str
    references: str
    english: str
    hinglish: str
    hindi: str | None = None


_NOTES = (
    StudyNote(RAMAYANA_EPISODE_REASON.pattern, "ayodhya:18.35 ayodhya:19.8 ayodhya:19.22",
              "Kaikeyi tells Rama that his father's promise requires him to spend fourteen years in the forest {0}. Rama agrees to honor Dasharatha's promise and explains that serving his father and obeying his command is his highest duty {1}{2}.",
              "Kaikeyi ne Ram se kaha ki pita ke vachan ke anusaar unhe chaudah saal van mein rehna hoga {0}. Ram ne Dasharatha ka vachan nibhane ke liye vanvas sweekar kiya. Unhone pita ki seva aur unki aagya ka paalan apna sabse bada kartavya bataya {1}{2}.",
              "कैकेयी ने राम से कहा कि पिता के वचन के अनुसार उन्हें चौदह वर्ष वन में रहना होगा {0}। राम ने दशरथ का वचन निभाने के लिए वनवास स्वीकार किया। उन्होंने पिता की सेवा और उनकी आज्ञा का पालन अपना सबसे बड़ा कर्तव्य बताया {1}{2}।"),
    StudyNote(RAMAYANA_EPISODE_REASON.pattern, "ayodhya:27.4 ayodhya:27.6",
              "Sita says that she shares her husband's fate and therefore sees forest life as her lot too {0}. She is determined to accompany Rama and says she would go ahead of him and tread down the thorns on the path {1}.",
              "Sita kehti hain ki ve apne pati ke bhaagya mein saajhedaar hain, isliye van mein rehna unka bhi bhaagya hai {0}. Ve Ram ke saath jaane ke liye dridh hain aur kehti hain ki ve unse aage chal kar raaste ke kaanton ko daba dengi {1}.",
              "सीता कहती हैं कि वे अपने पति के भाग्य की सहभागी हैं, इसलिए वन में रहना उनका भी भाग्य है {0}। वे राम के साथ जाने के लिए दृढ़ हैं और कहती हैं कि वे उनसे आगे चलकर रास्ते के काँटों को रौंद देंगी {1}।"),
    StudyNote(RAMAYANA_EPISODE_REASON.pattern, "sundara:36.2 sundara:36.3",
              "Hanuman presents the ring marked with Rama's name as proof that he is Rama's messenger {0}. He tells Sita that Rama gave him the ring so he could gain her trust and reassure her {1}.",
              "Hanuman Ram ke naam wali anguthi dikhakar apni pehchaan Ram ke doot ke roop mein batate hain {0}. Ve Sita se kehte hain ki Ram ne unhe yeh anguthi di thi taaki ve unka vishwas jeet saken aur unhe dhaadhas de saken {1}.",
              "हनुमान राम के नाम वाली अंगूठी दिखाकर अपनी पहचान राम के दूत के रूप में बताते हैं {0}। वे सीता से कहते हैं कि राम ने उन्हें यह अंगूठी दी थी ताकि वे उनका विश्वास जीत सकें और उन्हें ढाढ़स दे सकें {1}।"),
    StudyNote(r"responsib|accountab|zimmedar|jimmedar", "18.61 5.14 5.15 18.63",
              "Krishna describes the Lord dwelling in every heart {0}. He also says the Lord does not assign people's actions or take on their wrongdoing {1}{2}. He asks Arjuna to reflect and choose how to act {3}. Taken together, these verses leave room for personal responsibility {0}{3}.",
              "Krishna kehte hain ki Bhagwan har jeev ke hriday mein hain {0}. Bhagwan kisi ka karm tay nahi karte aur kisi ka paap apne upar nahi lete {1}{2}. Krishna Arjuna se vichar karke apni ichha se faisla karne ko kehte hain {3}. In shlokon ko saath padhein toh Ishwar par vishwas ke saath apne chunav ki zimmedari bhi bani rehti hai {0}{3}."),
    StudyNote(r"paap|sin\b|wrong|hatya|murder", "2.19 2.20 16.2 2.31",
              "The self survives the death of the body {0}{1}. Krishna also calls nonviolence a virtue {2}. His appeal to Arjuna concerns a warrior's duty in a particular battle {3}. These passages give no general permission to harm another person {1}{2}{3}.",
              "Gita mein sharir ki mrityu ke baad bhi atma ka astitva bana rehta hai {0}{1}. Krishna ahimsa ko daivi gun kehte hain {2}. Arjuna ko yuddh ki salah uske khaas kshatriya kartavya ke sandarbh mein di gayi hai {3}. Isliye atma ki amarta ko kisi ko haani pahunchane ki aam ijazat samajhna in shlokon se sahi nahi baithta {1}{2}{3}."),
    StudyNote(r"goals?|ambition|lakshya", "2.47 2.48 3.19",
              "You can set a goal. Krishna asks Arjuna to act without attachment to the fruits and to meet success and failure evenly {0}{1}. One practical reading is to let a goal guide your effort while accepting that you cannot guarantee the outcome {0}{2}.",
              "Lakshya rakh sakte ho. Krishna karm karne, phal ki aasakti chhodne aur safalta-asafalta mein santulan rakhne ko kehte hain {0}{1}. Jeevan mein iska ek arth hai ki goal disha de sakta hai, aur natija anishchit hone par bhi tum apna kartavya nibha sakte ho {0}{2}."),
    StudyNote(r"punish|dand|adharmi|wicked", "9.29 4.8 9.30",
              "Krishna describes himself as impartial towards all beings {0}. He names protecting the good and restoring dharma as reasons for his intervention {1}. Even a wrongdoer can turn to devotion {2}. One reading distinguishes responding to a harmful act from closing the door on the person who did it {0}{2}.",
              "Krishna sabhi jeevon ke prati samabhaav ki baat karte hain {0}. Ve sadhuon ki raksha aur dharma ki sthapana ko apne avatar ka uddeshya batate hain {1}. Galat acharan kar chuka vyakti bhi bhakti ki taraf mud sakta hai {2}. Is drishti se galat karm ko rokna aur vyakti ke sudhar ka raasta khula rakhna saath chal sakte hain {0}{2}."),
    StudyNote(r"kartavya|dut(?:y|ies)|act\b", "7.14 3.8 3.19",
              "Krishna describes maya as his power associated with the gunas {0}. He also tells Arjuna to carry out his duty and act without attachment {1}{2}. These verses give no basis for using ‘everything is maya’ to abandon one's responsibilities {0}{1}.",
              "Krishna maya ko teen gunon se bani apni shakti kehte hain {0}. Ve Arjuna ko apna kartavya karne aur aasakti chhodkar kaam karne ko kehte hain {1}{2}. In shlokon se yeh baat nahi nikalti ki ‘sab maya hai’ kehkar zimmedari chhod deni chahiye {0}{1}."),
    StudyNote(r"ahimsa|why|kyun|kyon", "1.31 2.31 2.38 16.2",
              "Arjuna sees no good in killing his own people {0}. Krishna appeals to a warrior's duty in a righteous battle and asks him to meet gain and loss evenly {1}{2}. The Gita also praises nonviolence {3}. This frames a conflict of duties specific to Arjuna's circumstances {0}{1}{3}.",
              "Arjuna apne hi logon ko maarne mein koi bhalaai nahi dekhte {0}. Krishna us yuddh ko Arjuna ke kshatriya kartavya se jodte hain aur laabh-haani mein samabhaav rakhne ko kehte hain {1}{2}. Gita ahimsa ko bhi daivi gun kehti hai {3}. Yahan do naitik chintaon ko Arjuna ki khaas paristhiti mein samajhna padta hai {0}{1}{3}."),
    StudyNote(r"contradict|virodh|tyag|surrender|abandon", "3.35 18.47 18.66",
              "Krishna commends doing one's own duty, even imperfectly {0}{1}. At the close he asks Arjuna to relinquish all dharmas and take refuge in him {2}. One reading distinguishes how Arjuna should act from where he places his ultimate trust {1}{2}.",
              "Krishna kehte hain ki apna dharma nibhana, chahe usmein kami ho, doosre ka dharma apnane se behtar hai {0}{1}. Ant mein ve sabhi dharmon ko tyagkar apni sharan mein aane ko kehte hain {2}. Ek vyakhya mein pehli baat batati hai ki karm kaise chunna hai, aur doosri ki antim bharosa kis par rakhna hai {1}{2}."),
    StudyNote(r"phal|fruit|consequence|responsib", "3.27 13.20 13.21 5.14",
              "The Gita attributes the processes of action to the gunas of nature {0}{3}. It distinguishes nature's role in producing action from the embodied self's experience of pleasure and pain. Attachment to the gunas connects the self with further birth {1}{2}.",
              "Gita kehti hai ki prakriti ke gun karm karte hain {0}{3}. Sukh-dukh ka anubhav jeev karta hai, aur gunon se uski aasakti ko aage ke janm se joda gaya hai {1}{2}. Is nazariye mein prakriti batati hai ki kriya kaise hoti hai, aur aasakti batati hai ki jeev uske phal se kaise bandhta hai {1}{2}."),
    StudyNote(r"kyun|kyon|why|justif|chhip|hiding", "kishkindha:17.21 kishkindha:18.19 kishkindha:18.40",
              "Vali objects that he was fighting Sugriva and did not expect Rama to strike unseen {0}. Rama says Vali wronged Sugriva by taking his wife Ruma {1}. To defend striking without a face-to-face challenge, Rama invokes royal hunting practice {2}. The episode preserves both Vali's objection and Rama's defence {0}{2}.",
              "Bali ki aapatti thi ki jab ve Sugriva se lad rahe the, tab saamne aaye bina Ram ka vaar karna anuchit tha {0}. Ram ne kaha ki Bali ne Sugriva ki patni Ruma ke saath adharm kiya tha {1}. Chhipkar vaar karne ke liye Ram ne rajao ki shikar-parampara ka tark bhi diya {2}. Is prasang mein Bali ka sawaal aur Ram ki safai dono milte hain {0}{2}."),
    StudyNote(r"kyun|kyon|why|nirdosh|innocen", "yuddha:116.18 yuddha:118.15 yuddha:118.17",
              "Distressed by public accusations, Sita asks Lakshmana to prepare the fire {0}. Rama later says he knew she was faithful and explains his silence as a way to convince the world {1}{2}. Sita's own words show what this demand cost her {0}.",
              "Sita khud Lakshmana se agni taiyar karne ko kehti hain aur batati hain ki jhoothe aarop se unhe kitni peeda hui {0}. Baad mein Ram kehte hain ki unhe Sita ki nishtha par bharosa tha aur unhone duniya ko vishwas dilane ke liye yeh hone diya {1}{2}."),
    StudyNote(r"kyun|kyon|why|justif|sahi", "aranya:18.17 aranya:18.20 aranya:18.21",
              "Shurpanakha rushes at Sita {0}. Rama tells Lakshmana to disfigure her, and Lakshmana cuts her nose and ears {1}{2}. Protecting Sita explains the immediate intervention. Whether that punishment was proportionate is an ethical judgment {0}{1}{2}.",
              "Shurpanakha Sita par jhapat padi {0}. Ram ke kehne par Lakshmana ne uski naak aur kaan kaate {1}{2}. Sita ko bachana hastakshep ka turant kaaran tha. Kya itna kathor dand uchit tha, yeh naitik sawaal hai. Shlok ghatna aur Ram ka aadesh darj karte hain {0}{1}{2}."),
    StudyNote(r"kartavya|dut(?:y|ies)|tyag|sacrif|sahi", "yuddha:116.19 yuddha:118.14 yuddha:118.15",
              "Sita describes being abandoned before an assembly by her husband {0}. Rama speaks of public criticism while acknowledging her fidelity {1}{2}. The episode lets readers weigh public trust against a spouse's duty of care. It gives no universal rule that one must override the other {0}{1}.",
              "Sita kehti hain ki unke pati ne sabha mein unhe tyaag diya {0}. Ram logon ki ninda ki chinta batate hain, jabki ve Sita ki nishtha ko jaante the {1}{2}. Yahan raja ki lokmat ki chinta aur Sita ki peeda dono dikhti hain. Is prasang se pati ka kartavya hamesha tyaag dene ka niyam nahi nikalta {0}{1}."),
    StudyNote(r"mention|where|kahan|zikr|ullekh|milti|version", "aranya:45.40 @manas-line",
              "In Valmiki's departure scene Lakshmana salutes Sita and leaves, looking back. The scene does not describe drawing a line {0}. A later reference occurs in Tulsidas's Lanka Kand, where Mandodari reminds Ravana of a line drawn by Rama's younger brother {1}.",
              "Valmiki ke is prasang mein Lakshmana Sita ko pranam karke baar-baar peechhe dekhte hue jaate hain. Yahan rekha kheenchne ka varnan nahi hai {0}. Tulsidas ke Lanka Kand mein Mandodari Ravana ko yaad dilati hain ki vah Ram ke chhote bhai ki kheechi rekha bhi paar nahi kar saka {1}."),
    StudyNote(r"taste|jhooth|jooth|prove|sanskrit", "aranya:74.17 @shabari-sanskrit",
              "Shabari says “मया तु विविधम् वन्यम् संचितम्”, meaning ‘I gathered various forest foods’ {1}. The verse describes collecting food for Rama. It does not say that she tasted berries before offering them {0}{1}.",
              "Shabari ke shabd hain “मया तु विविधम् वन्यम् संचितम्”, yaani ‘maine van ke tarah-tarah ke khaadya ikatthe kiye’ {1}. Is shlok mein Ram ke liye bhojan ikattha karne ka zikr hai. Ber chakhkar ya jhoothe karke khilane ki baat yahan nahi kahi gayi {0}{1}."),
    StudyNote(r"antar|compar|differ|version", "yuddha:116.18 yuddha:118.17 @manas-shadow @manas-fire",
              "In Valmiki's account Sita calls for the fire after public accusations, and Rama explains his silence as public vindication {0}{1}. In Tulsidas, Sita had already taken shelter in fire before the abduction and left her likeness behind {2}. At the ordeal the likeness disappears and Agni returns Sita to Rama {3}.",
              "Valmiki ke varnan mein aarop lagne par Sita agni taiyar karne ko kehti hain. Ram baad mein duniya ko vishwas dilane ka kaaran dete hain {0}{1}. Tulsidas ke yahan haran se pehle hi Sita agni mein chali gayi thi aur unka pratibimb reh gaya tha {2}. Agni pravesh mein vah pratibimb mit jaata hai aur Agni Sita ko Ram ko lauta dete hain {3}."),
    StudyNote(r"asli|maya|shadow|real sita", "aranya:49.16 @manas-shadow",
              "Valmiki's narrator identifies the person Ravana seizes as Sita {0}. In Tulsidas, before the abduction, Sita takes shelter in fire and leaves her likeness behind. It is this likeness that Ravana encounters {1}.",
              "Valmiki ke haran-prasang mein katha kehti hai ki Ravana ne Sita ko pakda {0}. Tulsidas ke Ramcharitmanas mein haran se pehle Sita agni mein surakshit ho jaati hain aur apna pratibimb chhod deti hain. Is roopantar mein Ravana ke saamne wahi chhaya-Sita hoti hain {1}."),
    StudyNote(r"stone|patthar|pathar", "bala:48.29 bala:49.16 bala:49.17",
              "In this Valmiki account Gautama condemns Ahalya to live unseen in the hermitage {0}. With Rama's arrival she becomes visible again and the princes greet her {1}{2}. The passage describes invisibility and release from the curse. It does not describe a transformation into stone {0}{2}.",
              "Valmiki ke is paath mein Gautama ka shaap tha ki Ahalya ashram mein sabki nazron se ojhal rahengi {0}. Ram ke aane par ve phir dikhai deti hain aur rajkumar unke charan chhoote hain {1}{2}. Yahan patthar banne ka varnan nahi hai {0}{2}."),
    StudyNote(r"original|scholar|addition|authentic|praman", "@uttara-history",
              "In the received seven-book Valmiki Ramayana, Uttara Kanda is book seven. Its relation to the earliest composition is a separate historical question. The Princeton editors discuss arguments for a later layer and early witnesses to some episodes. Those witnesses do not establish one certain date for the whole book {0}.",
              "Paramparagat saat-kand wali Valmiki Ramayana mein Uttar Kanda saatvan kand hai. Sabse purane rachna-star mein iska kya sthaan tha, yeh alag aitihasik sawaal hai. Princeton ke sampadak baad mein jude star ke paksh mein tark aur kuch prasangon ke praacheen pramaan dono par charcha karte hain. Poore kand ki ek nishchit tithi inse tay nahi hoti {0}."),
    StudyNote(r"human|manushya|mortal", "yuddha:117.11 yuddha:117.12 yuddha:117.13",
              "Both perspectives appear in the same dialogue. Rama identifies himself as a human being, Dasharatha's son {0}. Brahma then addresses him and identifies him as Narayana {1}{2}.",
              "Dono drishtiyan ek hi samvaad mein milti hain. Ram apne aap ko manushya aur Dasharatha ka putra batate hain {0}. Iske baad Brahma unhe Narayana ke roop mein pehchante hain {1}{2}."),
    StudyNote(r"antar|compar|differ|version", "@shambuka-valmiki @shambuka-manas",
              "Valmiki's Uttara Kanda narrates Rama killing the ascetic Shambuka and connects the event with a child's return to life {0}. Tulsidas omits this episode from the Ramcharitmanas, so there is no corresponding scene in that work {1}.",
              "Valmiki ke Uttar Kanda mein Ram tapasvi Shambuka ka vadh karte hain, aur katha is ghatna ko ek baalak ke phir jeevit hone se jodti hai {0}. Tulsidas ke Ramcharitmanas mein Shambuka-vadh ka yeh prasang nahi aata {1}."),
)


def study_answer(question, sources):
    query = question.casefold()
    if re.search(r"\b(translate|answer in|reply in|respond in|in (?:hindi|english|french)|mein jawab|how old|who wrote|when was|kab hua|who translated|write a|compose|essay)\b", query):
        return None
    hindi = re.search(r"[\u0900-\u097f]", query)
    by_ref = {s["topic_ref"]: "[" + s["citation_id"] + "]" for s in sources if s.get("topic_ref")}
    hinglish = re.search(r"\b(agar|kya|kyun|kyon|kaise|nahi|nahin|hai|hain|ka|ki|ko|toh|batao)\b", query)
    matches = []
    for note in _NOTES:
        refs = note.references.split()
        if (not hindi or note.hindi) and all(ref in by_ref for ref in refs) and re.search(note.intent, query):
            matches.append((note, refs))
    if not matches:
        return None
    # Generate a fresh synthesis when the question spans unrelated readings.
    note, refs = max(matches, key=lambda match: len(match[1]))
    if any(set(refs).isdisjoint(other_refs) for _, other_refs in matches):
        return None
    template = note.hindi if hindi else (note.hinglish if hinglish else note.english)
    return template.format(*(by_ref[ref] for ref in refs))

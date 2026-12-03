// Sensore di presenza per Pulcinella 2.0.
// PIR (es. HC-SR501) su pin 2. Quando qualcuno si avvicina scrive "PRESENZA" sulla seriale USB.
// In config.yaml:  sensors: { serial: /dev/ttyACM0, baud: 9600 }

const int PIR_PIN = 2;
const unsigned long PAUSA_MS = 20000;  // non più di un avviso ogni 20 s
unsigned long ultimo = 0;
int prima = LOW;

void setup() {
  pinMode(PIR_PIN, INPUT);
  pinMode(LED_BUILTIN, OUTPUT);
  Serial.begin(9600);
}

void loop() {
  int ora = digitalRead(PIR_PIN);
  digitalWrite(LED_BUILTIN, ora);
  if (ora == HIGH && prima == LOW && millis() - ultimo > PAUSA_MS) {
    Serial.println("PRESENZA");
    ultimo = millis();
  }
  prima = ora;
  delay(50);
}

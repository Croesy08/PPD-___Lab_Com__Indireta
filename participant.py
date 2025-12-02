import paho.mqtt.client as mqtt
import json
import time
import random
import threading  # não está sendo usado, mas deixei aqui mesmo

# tópicos usados no sistema
TOPIC_INIT = "ppd/init"
TOPIC_VOTE = "ppd/vote"
TOPIC_LEADER = "ppd/leader"
TOPIC_CHALLENGE = "ppd/challenge"
TOPIC_SOLUTION = "ppd/solution"

# estados da aplicação
STATE_INIT = 0
STATE_ELECTION = 1
STATE_RUNNING = 2


class Participant:
    def __init__(self, broker_host, broker_port):
        self.broker_host = broker_host
        self.broker_port = broker_port

        # id aleatório para cada participante
        self.client_id = random.randint(1, 65000)

        # descoberta dos outros clientes
        self.known_clients = set()
        self.discovery_started_at = None
        self.last_new_client_at = None
        self.DISCOVERY_TIMEOUT = 5.0  # segundos sem novidades

        # dados da eleição
        self.state = STATE_INIT
        self.votes = {}
        self.vote_id = random.randint(1, 99999)
        self.leader = None

        # cliente MQTT
        self.mqtt_client = mqtt.Client(client_id=f"ppd-{self.client_id}")
        self.mqtt_client.on_connect = self.on_connect
        self.mqtt_client.on_message = self.on_message

    # quando conecta no broker
    def on_connect(self, client, userdata, flags, rc):
        print(f"[{self.client_id}] Conectado ao broker (rc={rc})")

        client.subscribe(TOPIC_INIT)
        client.subscribe(TOPIC_VOTE)
        client.subscribe(TOPIC_LEADER)
        client.subscribe(TOPIC_CHALLENGE)
        client.subscribe(TOPIC_SOLUTION)

    # quando chega alguma mensagem
    def on_message(self, client, userdata, msg):
        payload = msg.payload.decode()
        data = json.loads(payload)

        # fase de descoberta
        if msg.topic == TOPIC_INIT and self.state == STATE_INIT:
            sender = data["client_id"]

            if self.discovery_started_at is None:
                self.discovery_started_at = time.time()

            if sender not in self.known_clients:
                self.known_clients.add(sender)
                self.last_new_client_at = time.time()

            print(f"[{self.client_id}] (INIT) recebi ClientID={sender}. total={len(self.known_clients)}")

        # fase de eleição
        elif msg.topic == TOPIC_VOTE and self.state == STATE_ELECTION:
            cid = data["client_id"]
            vid = data["vote_id"]
            self.votes[cid] = vid
            print(f"[{self.client_id}] (ELECTION) voto recebido: {cid} -> {vid}")

            # quando já tenho voto de todo mundo, decido o líder
            if len(self.votes) == len(self.known_clients):
                self.decide_leader()

        # mensagem avisando quem é o líder
        elif msg.topic == TOPIC_LEADER:
            self.leader = data["leader"]
            print(f"[{self.client_id}] líder definido: {self.leader}")
            self.state = STATE_RUNNING

        # desafio enviado pelo líder
        elif msg.topic == TOPIC_CHALLENGE:
            print(f"[{self.client_id}] desafio recebido: {data}")

        # solução de algum participante (não implementei de fato a lógica)
        elif msg.topic == TOPIC_SOLUTION:
            print(f"[{self.client_id}] solução recebida: {data}")

    # publica o próprio ID para ser descoberto
    def publish_init(self):
        msg = {"client_id": self.client_id}
        self.mqtt_client.publish(TOPIC_INIT, json.dumps(msg))

    # verifica se acabou a descoberta (ninguém novo apareceu)
    def check_discovery_finished(self):
        if self.discovery_started_at is None:
            return False

        agora = time.time()
        base = self.last_new_client_at or self.discovery_started_at

        if agora - base >= self.DISCOVERY_TIMEOUT:
            print()
            print(f"[{self.client_id}] (INIT) descoberta encerrada.")
            print(f"[{self.client_id}] clientes finais: {self.known_clients}")
            print()
            self.state = STATE_ELECTION
            self.start_election()
            return True

        return False

    # começa a fase de eleição
    def start_election(self):
        print(f"[{self.client_id}] === FASE ELECTION ===")
        msg = {"client_id": self.client_id, "vote_id": self.vote_id}
        self.votes[self.client_id] = self.vote_id
        self.mqtt_client.publish(TOPIC_VOTE, json.dumps(msg))

    # escolhe o líder com base no maior vote_id
    def decide_leader(self):
        # pega o maior valor de vote_id
        maior = max(self.votes.values())
        for cid, vid in self.votes.items():
            if vid == maior:
                self.leader = cid
                break

        print()
        print(f"[{self.client_id}] líder eleito: {self.leader}")
        print()

        msg = {"leader": self.leader}
        self.mqtt_client.publish(TOPIC_LEADER, json.dumps(msg))

        self.state = STATE_RUNNING

        # se eu for o líder, mando o desafio
        if self.leader == self.client_id:
            self.start_challenge()

    # só o líder chama isso
    def start_challenge(self):
        print(f"[{self.client_id}] sou o líder, publicando desafio...")
        msg = {"challenge": "hash_aleatorio", "txid": 1}
        self.mqtt_client.publish(TOPIC_CHALLENGE, json.dumps(msg))

    # laço principal
    def run(self):
        self.mqtt_client.connect(self.broker_host, self.broker_port, 60)
        self.mqtt_client.loop_start()

        while True:
            if self.state == STATE_INIT:
                self.publish_init()
                self.check_discovery_finished()
            time.sleep(1)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--broker", type=str, default="broker.emqx.io")
    parser.add_argument("--port", type=int, default=1883)
    args = parser.parse_args()

    p = Participant(broker_host=args.broker, broker_port=args.port)
    p.run()

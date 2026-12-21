#include "PluginProcessor.h"
#include "PluginEditor.h"

juce::AudioProcessorValueTreeState::ParameterLayout VstAiDemoAudioProcessor::createParameterLayout()
{
    juce::AudioProcessorValueTreeState::ParameterLayout layout;
    layout.add(std::make_unique<juce::AudioParameterFloat>(
        "delayTime",
        "Delay Time",
        1.0f,
        5000.0f,
        500.0f));
    return layout;
}

VstAiDemoAudioProcessor::VstAiDemoAudioProcessor()
    : AudioProcessor(BusesProperties()
          .withInput("Input",  juce::AudioChannelSet::stereo(), true)
          .withOutput("Output", juce::AudioChannelSet::stereo(), true)),
      apvts(*this, nullptr, "PARAMETERS", createParameterLayout())
{
}

void VstAiDemoAudioProcessor::prepareToPlay(double sampleRate, int /*samplesPerBlock*/)
{
    const int numChannels = getTotalNumInputChannels();
    // Maximum delay = 5000 ms
    delayBufferSize = static_cast<int>(sampleRate * 5.0) + 1;
    delayBuffer.setSize(numChannels, delayBufferSize);
    delayBuffer.clear();
    writePosition = 0;
}

void VstAiDemoAudioProcessor::releaseResources()
{
    delayBuffer.setSize(0, 0);
}

bool VstAiDemoAudioProcessor::isBusesLayoutSupported(const BusesLayout& layouts) const
{
    const auto input  = layouts.getMainInputChannelSet();
    const auto output = layouts.getMainOutputChannelSet();
    return input == output &&
           (output == juce::AudioChannelSet::mono() ||
            output == juce::AudioChannelSet::stereo());
}

void VstAiDemoAudioProcessor::processBlock(juce::AudioBuffer<float>& buffer,
                                            juce::MidiBuffer& midiMessages)
{
    juce::ScopedNoDenormals noDenormals;
    juce::ignoreUnused(midiMessages);

    const int numChannels = buffer.getNumChannels();
    const int numSamples  = buffer.getNumSamples();

    // Read delay time in ms and convert to samples
    const float delayMs      = apvts.getRawParameterValue("delayTime")->load();
    const double sampleRate  = getSampleRate();
    const int delaySamples   = juce::jlimit(1,
                                             delayBufferSize - 1,
                                             static_cast<int>(delayMs * 0.001 * sampleRate));

    for (int ch = 0; ch < numChannels; ++ch)
    {
        const float* inputData   = buffer.getReadPointer(ch);
        float*       outputData  = buffer.getWritePointer(ch);
        float*       delayData   = delayBuffer.getWritePointer(ch);

        for (int s = 0; s < numSamples; ++s)
        {
            const int readPos = (writePosition + delayBufferSize - delaySamples) % delayBufferSize;

            // Write dry input into delay buffer
            delayData[writePosition] = inputData[s];

            // Output is delayed signal (pure delay, no mix / feedback as unspecified)
            outputData[s] = delayData[readPos];

            if (ch == numChannels - 1)
                writePosition = (writePosition + 1) % delayBufferSize;
        }
    }
}

juce::AudioProcessorEditor* VstAiDemoAudioProcessor::createEditor()
{
    return new VstAiDemoAudioProcessorEditor(*this);
}

void VstAiDemoAudioProcessor::getStateInformation(juce::MemoryBlock& destData)
{
    auto state = apvts.copyState();
    std::unique_ptr<juce::XmlElement> xml(state.createXml());
    copyXmlToBinary(*xml, destData);
}

void VstAiDemoAudioProcessor::setStateInformation(const void* data, int sizeInBytes)
{
    std::unique_ptr<juce::XmlElement> xml(getXmlFromBinary(data, sizeInBytes));
    if (xml != nullptr && xml->hasTagName(apvts.state.getType()))
        apvts.replaceState(juce::ValueTree::fromXml(*xml));
}

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter()
{
    return new VstAiDemoAudioProcessor();
}
